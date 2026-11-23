package com.nongdam.backend.global.storage;

import org.springframework.http.HttpStatus;
import org.springframework.web.multipart.MultipartFile;
import org.springframework.web.server.ResponseStatusException;

import java.io.IOException;
import java.io.InputStream;
import java.util.Locale;
import java.util.Map;
import java.util.Set;

public final class ImageValidator {
    public static final long MAX_FILE_SIZE = 5L * 1024 * 1024;

    private static final Map<String, String> MIME_TYPES = Map.of(
            "jpg", "image/jpeg",
            "jpeg", "image/jpeg",
            "png", "image/png"
    );
    private static final Set<String> ALLOWED_EXTENSIONS = MIME_TYPES.keySet();

    private ImageValidator() {
    }

    public static String validate(MultipartFile file) {
        if (file == null || file.isEmpty()) {
            throw badRequest("비어 있는 이미지는 첨부할 수 없습니다.");
        }
        if (file.getSize() > MAX_FILE_SIZE) {
            throw badRequest("이미지는 파일 하나당 5MB 이하만 첨부할 수 있습니다.");
        }

        String extension = extensionOf(file.getOriginalFilename());
        if (!ALLOWED_EXTENSIONS.contains(extension)) {
            throw badRequest("JPG, JPEG, PNG 형식의 이미지만 첨부할 수 있습니다.");
        }

        // 브라우저·OS 에 따라 같은 형식을 다른 MIME 으로 보내는 경우가 있어 별칭까지 허용한다.
        // (구형 IE 계열은 image/pjpeg, image/x-png 를 보낸다)
        String contentType = file.getContentType();
        if (!isAllowedContentType(extension, contentType)) {
            throw badRequest("파일 형식과 MIME 타입이 일치하지 않습니다.");
        }

        try (InputStream inputStream = file.getInputStream()) {
            byte[] header = inputStream.readNBytes(12);
            if (!matchesSignature(extension, header)) {
                throw badRequest("이미지 파일의 실제 형식을 확인할 수 없습니다.");
            }
        } catch (IOException e) {
            throw new ResponseStatusException(HttpStatus.BAD_REQUEST, "이미지 파일을 읽을 수 없습니다.", e);
        }
        return extension;
    }

    /** 확장자에 대해 허용되는 MIME 타입 (별칭 포함) */
    private static boolean isAllowedContentType(String extension, String contentType) {
        if (contentType == null) return false;
        return switch (extension) {
            case "jpg", "jpeg" -> contentType.equalsIgnoreCase("image/jpeg")
                    || contentType.equalsIgnoreCase("image/pjpeg");
            case "png" -> contentType.equalsIgnoreCase("image/png")
                    || contentType.equalsIgnoreCase("image/x-png");
            default -> false;
        };
    }

    public static String extensionOf(String filename) {
        if (filename == null) return "";
        String normalized = filename.replace('\\', '/');
        int slash = normalized.lastIndexOf('/');
        int dot = normalized.lastIndexOf('.');
        if (dot <= slash || dot == normalized.length() - 1) return "";
        return normalized.substring(dot + 1).toLowerCase(Locale.ROOT);
    }

    private static boolean matchesSignature(String extension, byte[] bytes) {
        return switch (extension) {
            case "jpg", "jpeg" -> startsWith(bytes, 0xFF, 0xD8, 0xFF);
            case "png" -> startsWith(bytes, 0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A);
            default -> false;
        };
    }

    private static boolean startsWith(byte[] actual, int... expected) {
        if (actual.length < expected.length) return false;
        for (int i = 0; i < expected.length; i++) {
            if ((actual[i] & 0xFF) != expected[i]) return false;
        }
        return true;
    }

    private static ResponseStatusException badRequest(String message) {
        return new ResponseStatusException(HttpStatus.BAD_REQUEST, message);
    }
}
