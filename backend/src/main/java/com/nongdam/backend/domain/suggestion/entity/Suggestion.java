package com.nongdam.backend.domain.suggestion.entity;
import com.nongdam.backend.domain.member.entity.Member;
import jakarta.persistence.*; import lombok.*; import org.hibernate.annotations.CreationTimestamp; import org.hibernate.annotations.UpdateTimestamp; import java.time.LocalDateTime;
@Entity @Table(name="suggestions") @Getter @NoArgsConstructor(access=AccessLevel.PROTECTED) @Builder @AllArgsConstructor
public class Suggestion {
 @Id @GeneratedValue(strategy=GenerationType.IDENTITY) @Column(name = "suggestion_id") private Long id;
 @ManyToOne(fetch=FetchType.LAZY,optional=false) @JoinColumn(name="member_id") private Member member;
 @Column(nullable=false,length=200) private String title; @Column(nullable=false,columnDefinition="TEXT") private String content;
 @Enumerated(EnumType.STRING) @Column(nullable=false,length=20) private SuggestionCategory category;
 @Enumerated(EnumType.STRING) @Column(nullable=false,length=20) @Builder.Default private SuggestionStatus status=SuggestionStatus.BEFORE_RECEIPT;
 @Column(name="is_secret",nullable=false) @Builder.Default private boolean secret=true;
 @CreationTimestamp @Column(updatable=false) private LocalDateTime createdAt; @UpdateTimestamp private LocalDateTime updatedAt;
 public void update(String title,String content,SuggestionCategory category){this.title=title;this.content=content;this.category=category;}
 public void changeStatus(SuggestionStatus status){this.status=status;}
}
