package com.nongdam.backend.domain.suggestion.repository;
import com.nongdam.backend.domain.suggestion.entity.*; import org.springframework.data.jpa.repository.JpaRepository; import java.util.List;
public interface SuggestionCommentRepository extends JpaRepository<SuggestionComment,Long>{List<SuggestionComment> findAllBySuggestionIdOrderByCreatedAtAsc(Long id); List<SuggestionComment> findAllByMemberIdOrderByCreatedAtDesc(Long memberId); boolean existsBySuggestionIdAndAuthorType(Long id,SuggestionCommentAuthorType type);}
