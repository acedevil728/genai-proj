package com.pht.prs.parser;

import com.pht.common.alarm.AlarmCode;
import com.pht.common.alarm.AlarmContext;
import com.pht.common.alarm.AlarmManager;
import com.pht.common.config.ConfigLoader;
import com.pht.prs.dispatch.ParseTask;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import org.xml.sax.SAXException;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

/**
 * Scanner 노광 결과 XML 파서 (SCN_RES).
 * <p>
 * 파일 크기가 수백 KB~수 MB 수준이라 DOM 으로 한 번에 읽는다.
 * schemaVersion 이 지원 목록(schema.supported.scn)에 없으면 파일 전체를 파싱하지 않는다.
 */
public class ScannerResultXmlParser {

    private static final Logger log = LoggerFactory.getLogger(ScannerResultXmlParser.class);

    /** Wafer 하위 필수 요소 */
    private static final List<String> REQUIRED_ELEMENTS = List.of(
            "Dose", "FocusOffset", "Leveling", "AlignResult", "OverlayX", "OverlayY", "ShotCount", "Status");

    private static final String STATUS_REJECTED = "REJECTED";

    public ScannerResult parse(byte[] content, ParseTask task) throws ParseException {
        String fileName = task.getFileName();
        long size = task.getFileSize();
        AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(task.getLotId())
                .file(fileName, size);

        Document doc;
        try {
            DocumentBuilder builder = newBuilder();
            doc = builder.parse(new ByteArrayInputStream(content));
        } catch (SAXException e) {
            // 전송 중단으로 잘린 파일이면 "XML document structures must start and end within the same entity."
            AlarmManager.raise(AlarmCode.PRS_XML_PARSE_ERROR, ctx,
                    "XML parse error: file={}, size={}, cause={}", fileName, size, e.getMessage());
            throw new ParseException("xml parse error: " + fileName, e);
        } catch (IOException | ParserConfigurationException e) {
            throw new ParseException("xml read error: " + fileName, e);
        }

        Element root = doc.getDocumentElement();
        if (!checkSchemaVersion(root, task)) {
            throw new ParseException("unsupported schema version: " + root.getAttribute("schemaVersion"));
        }

        ScannerResult result = new ScannerResult();
        result.setSchemaVersion(root.getAttribute("schemaVersion"));

        Element lotEl = firstChild(root, "Lot");
        if (lotEl == null) {
            log.error("Lot element not found: file={}, root={}", fileName, root.getNodeName());
            throw new ParseException("Lot element missing: " + fileName);
        }
        result.setLotId(lotEl.getAttribute("id"));
        result.setProduct(lotEl.getAttribute("product"));
        result.setLayer(lotEl.getAttribute("layer"));
        result.setRecipeId(lotEl.getAttribute("recipe"));
        result.setReticleId(lotEl.getAttribute("reticle"));
        result.setEqpId(lotEl.getAttribute("eqp"));
        result.setStartTime(lotEl.getAttribute("startTime"));
        result.setEndTime(lotEl.getAttribute("endTime"));

        NodeList waferNodes = lotEl.getElementsByTagName("Wafer");
        for (int i = 0; i < waferNodes.getLength(); i++) {
            Element waferEl = (Element) waferNodes.item(i);
            ScannerResult.Wafer wafer = readWafer(waferEl, result, task);
            if (wafer == null) {
                continue;
            }
            if (STATUS_REJECTED.equals(wafer.status())) {
                // 노광하지 않고 반출된 웨이퍼는 결과에서 제외
                log.info("Wafer rejected by scanner, skipped: lot={}, wafer={}, reason={}", result.getLotId(), wafer.waferId(), wafer.values().get("RejectReason"));
                continue;
            }
            result.getWafers().add(wafer);
        }
        log.debug("Scanner result parsed: file={}, lot={}, wafers={}/{}",
                fileName, result.getLotId(), result.getWafers().size(), waferNodes.getLength());
        return result;
    }

    /**
     * schemaVersion 속성 검사. 지원하지 않는 버전이면 false.
     */
    boolean checkSchemaVersion(Element root, ParseTask task) {
        String version = root.getAttribute("schemaVersion");
        String supported = ConfigLoader.get("schema.supported.scn");
        List<String> supportedList = Arrays.stream(supported.split(",")).map(String::trim).toList();

        if (!supportedList.contains(version)) {
            AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(task.getEqpId()).lot(task.getLotId())
                    .file(task.getFileName(), task.getFileSize());
            AlarmManager.raise("PRS-E-2015", ctx,
                    "Unsupported schema version: file={}, version={}, supported={}", task.getFileName(), version, supported);
            return false;
        }
        return true;
    }

    /**
     * Wafer 요소 1개 읽기. 필수 요소가 빠져 있으면 알람 후 null.
     */
    ScannerResult.Wafer readWafer(Element waferEl, ScannerResult lot, ParseTask task) {
        String waferId = waferEl.getAttribute("id");
        int slot = parseSlot(waferEl.getAttribute("slot"));
        Map<String, String> values = ScannerResult.newValueMap();

        // REJECTED 웨이퍼는 측정값 없이 Status/RejectReason 만 기록된다
        String status = text(waferEl, "Status");
        boolean rejected = STATUS_REJECTED.equals(status);

        for (String name : REQUIRED_ELEMENTS) {
            String v = text(waferEl, name);
            if (v == null && !rejected) {
                AlarmContext ctx = AlarmContext.of(task.getTxId()).eqp(lot.getEqpId()).lot(lot.getLotId())
                        .wafer(waferId).file(task.getFileName(), task.getFileSize());
                AlarmManager.raise(AlarmCode.PRS_XML_REQUIRED_MISSING, ctx,
                        "Required element missing: element={}, file={}", name, task.getFileName());
                return null;
            }
            if (v != null && !"Status".equals(name)) {
                values.put(name, v);
            }
        }
        if (rejected) {
            values.put("RejectReason", text(waferEl, "RejectReason"));
        }
        return new ScannerResult.Wafer(waferId, slot, values, status);
    }

    private static String text(Element parent, String name) {
        Element el = firstChild(parent, name);
        if (el == null) {
            return null;
        }
        String t = el.getTextContent();
        return t == null ? null : t.trim();
    }

    private static Element firstChild(Element parent, String name) {
        for (Node n = parent.getFirstChild(); n != null; n = n.getNextSibling()) {
            if (n.getNodeType() == Node.ELEMENT_NODE && name.equals(n.getNodeName())) {
                return (Element) n;
            }
        }
        return null;
    }

    private static int parseSlot(String s) {
        try {
            return Integer.parseInt(s.trim());
        } catch (NumberFormatException e) {
            return 0;
        }
    }

    private static DocumentBuilder newBuilder() throws ParserConfigurationException {
        DocumentBuilderFactory f = DocumentBuilderFactory.newInstance();
        f.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
        f.setNamespaceAware(false);
        return f.newDocumentBuilder();
    }
}
