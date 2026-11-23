package com.nongdam.backend.global.storage;

import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.util.StringUtils;
import org.springframework.web.multipart.MultipartFile;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.StandardCopyOption;
import java.util.UUID;

/**
 * 로컬 디스크 저장소 구현.
 *
 * 검증은 ImageValidator 로 일원화했다(용량 5MB, 확장자 jpg/jpeg/png,
 * MIME 대조, Magic Byte 시그니처 확인). 예전에는 이 클래스 안에 같은 검증이
 * 중복 구현돼 있었는데, 규칙이 두 곳으로 갈리면 한쪽만 고쳐지는 문제가 생겨 합쳤다.
 *
 * 저장 경로는 file.storage-dir 하나로 통일했고, 용도별로 하위 디렉터리를 나눈다.
 *   프로필 사진  -> {storage-dir}/avatars/{uuid}.{ext}
 *   게시글 첨부  -> {storage-dir}/{uuid}.{ext}
 */
@Slf4j
@Service
public class LocalFileStorageService implements FileStorageService {

    private final Path storageRoot;
    private final String publicPath;

    public LocalFileStorageService(
            @Value("${file.storage-dir:./uploads}") String storageDirectory,
            @Value("${file.public-path:/uploads}") String publicPath) {
        this.storageRoot = Paths.get(storageDirectory).toAbsolutePath().normalize();
        this.publicPath = trimTrailingSlash(publicPath);
        try {
            Files.createDirectories(this.storageRoot);
        } catch (IOException e) {
            log.error("업로드 기본 디렉터리 생성 실패: {}", storageRoot, e);
            throw new IllegalStateException("업로드 디렉터리를 초기화할 수 없습니다.", e);
        }
    }

    @Override
    public StoredImage store(MultipartFile file, String subdirectory) {
        // 검증 실패 시 ImageValidator 가 400 ResponseStatusException 을 던진다.
        String extension = ImageValidator.validate(file);
        String storedName = UUID.randomUUID().toString().replace("-", "") + "." + extension;

        Path targetDir = resolveInsideRoot(subdirectory);
        Path targetPath = targetDir.resolve(storedName).normalize();
        if (!targetPath.startsWith(targetDir)) {
            throw new IllegalArgumentException("경로 탐색 공격이 감지되었습니다.");
        }

        try {
            Files.createDirectories(targetDir);
            // transferTo 대신 스트림 복사를 쓴다. ImageValidator 가 이미 스트림을 한 번 열었고,
            // 일부 구현에서 transferTo 를 뒤이어 호출하면 임시파일이 이미 소비돼 실패한다.
            try (InputStream inputStream = file.getInputStream()) {
                Files.copy(inputStream, targetPath, StandardCopyOption.REPLACE_EXISTING);
            }
        } catch (IOException e) {
            log.error("파일 저장 중 입출력 오류 발생: {}", targetPath, e);
            throw new IllegalStateException("파일을 저장하지 못했습니다.", e);
        }

        String url = StringUtils.hasText(subdirectory)
                ? publicPath + "/" + normalizeSubdirectory(subdirectory) + "/" + storedName
                : publicPath + "/" + storedName;

        log.info("파일 업로드 성공: {} -> {}", targetPath, url);
        return new StoredImage(url, originalName(file.getOriginalFilename()), file.getSize());
    }

    @Override
    public void delete(String publicUrl) {
        if (!StringUtils.hasText(publicUrl)) {
            return;
        }

        String relativePath = publicUrl;
        String prefix = publicPath + "/";
        if (relativePath.startsWith(prefix)) {
            relativePath = relativePath.substring(prefix.length());
        }
        if (!StringUtils.hasText(relativePath) || relativePath.contains("..")) {
            log.warn("유효하지 않은 삭제 대상 경로: {}", publicUrl);
            return;
        }

        try {
            Path targetPath = storageRoot.resolve(relativePath).normalize();
            if (!targetPath.startsWith(storageRoot)) {
                log.warn("저장소 밖을 가리키는 삭제 요청 무시: {}", publicUrl);
                return;
            }
            if (Files.deleteIfExists(targetPath)) {
                log.info("파일 삭제 완료: {}", targetPath);
            }
        } catch (IOException e) {
            // 파일 정리 실패가 DB 트랜잭션을 막지 않도록 best effort 로 처리한다.
            log.warn("파일 삭제 실패: {}", publicUrl, e);
        }
    }

    private Path resolveInsideRoot(String subdirectory) {
        if (!StringUtils.hasText(subdirectory)) {
            return storageRoot;
        }
        Path dir = storageRoot.resolve(normalizeSubdirectory(subdirectory)).normalize();
        if (!dir.startsWith(storageRoot)) {
            throw new IllegalArgumentException("유효하지 않은 저장 경로입니다.");
        }
        return dir;
    }

    private String normalizeSubdirectory(String subdirectory) {
        String cleaned = subdirectory.replace('\\', '/').replaceAll("^/+|/+$", "");
        if (cleaned.contains("..")) {
            throw new IllegalArgumentException("유효하지 않은 저장 경로입니다.");
        }
        return cleaned;
    }

    private String originalName(String filename) {
        if (!StringUtils.hasText(filename)) {
            return "image";
        }
        String normalized = filename.replace('\\', '/');
        String basename = normalized.substring(normalized.lastIndexOf('/') + 1);
        return basename.length() > 255 ? basename.substring(0, 255) : basename;
    }

    private static String trimTrailingSlash(String value) {
        if (!StringUtils.hasText(value)) {
            return "/uploads";
        }
        return value.endsWith("/") ? value.substring(0, value.length() - 1) : value;
    }
}
