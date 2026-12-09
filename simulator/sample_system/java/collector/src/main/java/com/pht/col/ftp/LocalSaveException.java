package com.pht.col.ftp;

import java.io.IOException;
import java.nio.file.Path;

/**
 * 수집 파일 로컬 저장 실패 (디스크 공간 부족, 권한 등).
 * <p>
 * 원격 전송 오류와 달리 재시도해도 같은 결과이므로 재시도 대상에서 제외한다.
 */
public class LocalSaveException extends IOException {

    private final transient Path path;

    public LocalSaveException(Path path, IOException cause) {
        super("local save failed: " + path + " (" + cause.getMessage() + ")", cause);
        this.path = path;
    }

    public Path getPath() {
        return path;
    }
}
