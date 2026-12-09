package com.pht.prs.parser;

import com.pht.prs.dispatch.ParseTask;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.NamedNodeMap;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import org.xml.sax.SAXException;

import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;
import java.io.ByteArrayInputStream;
import java.io.IOException;

/**
 * Scanner 이벤트 XML 파서 (SCN_EVT, 시간당 1파일).
 * <p>
 * 결과 XML 과 같은 방식(DOM)으로 처리한다. &lt;Event time eqp code lot wafer&gt; 요소를 이벤트 1건으로 본다.
 * WAFER_REJECT 이벤트도 여기서 같이 들어온다.
 */
public class ScannerEventXmlParser {

    private static final Logger log = LoggerFactory.getLogger(ScannerEventXmlParser.class);

    public ParseResult<EventRecord> parse(byte[] content, ParseTask task) throws ParseException {
        Document doc;
        try {
            DocumentBuilderFactory f = DocumentBuilderFactory.newInstance();
            f.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
            f.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
            doc = f.newDocumentBuilder().parse(new ByteArrayInputStream(content));
        } catch (SAXException | IOException | ParserConfigurationException e) {
            log.error("Scanner event xml parse failed: file={}, size={}, cause={}",
                    task.getFileName(), task.getFileSize(), e.getMessage());
            throw new ParseException("scanner event parse failed: " + task.getFileName(), e);
        }

        ParseResult<EventRecord> result = new ParseResult<>();
        NodeList events = doc.getElementsByTagName("Event");
        for (int i = 0; i < events.getLength(); i++) {
            Element ev = (Element) events.item(i);
            String code = ev.getAttribute("code");
            if (code.isEmpty()) {
                result.addFail();
                continue;
            }
            String eqp = ev.getAttribute("eqp").isEmpty() ? task.getEqpId() : ev.getAttribute("eqp");
            EventRecord rec = new EventRecord(ev.getAttribute("time"), eqp, code,
                    ev.getAttribute("lot"), ev.getAttribute("wafer"));
            NamedNodeMap attrs = ev.getAttributes();
            for (int a = 0; a < attrs.getLength(); a++) {
                Node at = attrs.item(a);
                rec.putAttr(at.getNodeName(), at.getNodeValue());
            }
            String text = ev.getTextContent();
            if (text != null && !text.isBlank()) {
                rec.putAttr("detail", text.trim());
            }
            result.addSuccess(rec, rec.getLotId());
        }
        log.debug("Scanner events parsed: file={}, events={}", task.getFileName(), result.getTotalCnt());
        return result;
    }
}
