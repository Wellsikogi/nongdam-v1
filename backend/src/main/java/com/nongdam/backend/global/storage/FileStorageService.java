package com.nongdam.backend.global.storage;

import org.springframework.web.multipart.MultipartFile;

/**
 * 업로드 파일 저장소.
 *
 * develop 머지 과정에서 두 갈래로 만들어졌던 것을 하나로 합쳤다.
 *  - 마이페이지(프로필 사진): storeFile(file, "avatars") / deleteFile(url)  — URL 만 필요
 *  - 자유게시판(첨부 이미지): store(file) / delete(url)                      — 원본명·크기까지 필요
 * 두 호출 형태를 모두 유지해 양쪽 서비스 코드를 손대지 않는다.
 *
 * 인터페이스로 둔 이유는 나중에 S3 로 옮길 때 구현체만 갈아끼우기 위함이다.
 * 실제 저장 위치·검증 규칙은 LocalFileStorageService 와 ImageValidator 가 담당한다.
 */
public interface FileStorageService {

    /**
     * 저장 결과 메타데이터.
     *
     * @param url          클라이언트 접근 URL (예: "/uploads/avatars/uuid.png")
     * @param originalName 사용자가 올린 원본 파일명
     * @param sizeBytes    바이트 크기
     */
    record StoredImage(String url, String originalName, long sizeBytes) {
    }

    /**
     * 파일을 하위 디렉터리에 저장한다.
     *
     * @param subdirectory 저장 하위 디렉터리 (예: "avatars"). null/빈 값이면 저장소 루트.
     */
    StoredImage store(MultipartFile file, String subdirectory);

    /**
     * 저장된 파일을 물리적으로 삭제한다. 저장소 밖을 가리키는 경로는 무시한다.
     */
    void delete(String publicUrl);

    /** 하위 디렉터리 없이 저장소 루트에 저장 (게시판 첨부가 쓰는 형태) */
    default StoredImage store(MultipartFile file) {
        return store(file, null);
    }

    /** URL 만 필요한 호출부용 (마이페이지 아바타가 쓰는 형태) */
    default String storeFile(MultipartFile file, String subdirectory) {
        return store(file, subdirectory).url();
    }

    /** delete 의 별칭 — 마이페이지 코드가 쓰는 이름 */
    default void deleteFile(String fileUrl) {
        delete(fileUrl);
    }
}
