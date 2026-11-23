package com.nongdam.backend.domain.suggestion.dto;
import com.nongdam.backend.domain.suggestion.entity.*; import lombok.*; import java.time.LocalDateTime;
@Getter @Builder public class SuggestionResponse{private String id,title,content,authorNickname,category,status; private boolean hasAdminReply; private LocalDateTime createdAt;
 public static SuggestionResponse from(Suggestion s,boolean reply){return builder().id(""+s.getId()).title(s.getTitle()).content(s.getContent()).authorNickname(s.getMember().getNickname()).category(s.getCategory().name().toLowerCase()).status(label(s.getStatus())).hasAdminReply(reply).createdAt(s.getCreatedAt()).build();}
 private static String label(SuggestionStatus s){return switch(s){case BEFORE_RECEIPT->"접수 전";case RECEIVED->"접수 완료";case REVIEWING->"검토 중";case IN_PROGRESS->"반영 중";case COMPLETED->"반영 완료";case REJECTED->"반려";};}}
