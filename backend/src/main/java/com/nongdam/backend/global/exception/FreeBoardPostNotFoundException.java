package com.nongdam.backend.global.exception;
public class FreeBoardPostNotFoundException extends RuntimeException {
    public FreeBoardPostNotFoundException(Long postId) { super("게시글을 찾을 수 없습니다. postId=" + postId); }
}
