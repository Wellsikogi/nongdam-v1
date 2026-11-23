package com.nongdam.backend.domain.suggestion.entity;
import com.nongdam.backend.domain.member.entity.Member; import jakarta.persistence.*; import lombok.*; import org.hibernate.annotations.CreationTimestamp; import org.hibernate.annotations.UpdateTimestamp; import java.time.LocalDateTime;
@Entity @Table(name="suggestion_comments") @Getter @NoArgsConstructor(access=AccessLevel.PROTECTED) @Builder @AllArgsConstructor
public class SuggestionComment {
 @Id @GeneratedValue(strategy=GenerationType.IDENTITY) @Column(name = "comment_id") private Long id;
 @ManyToOne(fetch=FetchType.LAZY,optional=false) @JoinColumn(name="suggestion_id") private Suggestion suggestion;
 @ManyToOne(fetch=FetchType.LAZY,optional=false) @JoinColumn(name="member_id") private Member member;
 @Enumerated(EnumType.STRING) @Column(name="author_type",nullable=false,length=20) private SuggestionCommentAuthorType authorType;
 @Column(nullable=false,columnDefinition="TEXT") private String content;
 @CreationTimestamp @Column(updatable=false) private LocalDateTime createdAt; @UpdateTimestamp private LocalDateTime updatedAt;
 public void update(String content){this.content=content;}
}
