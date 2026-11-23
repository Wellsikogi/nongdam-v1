package com.nongdam.backend.global.exception;
public class FreeBoardCommentNotFoundException extends RuntimeException {
    public FreeBoardCommentNotFoundException(Long commentId) { super("댓글을 찾을 수 없습니다. commentId=" + commentId); }
}
