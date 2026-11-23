package com.nongdam.backend.domain.suggestion.repository;
import com.nongdam.backend.domain.suggestion.entity.Suggestion; import org.springframework.data.jpa.repository.JpaRepository; import java.util.List;
public interface SuggestionRepository extends JpaRepository<Suggestion,Long>{List<Suggestion> findAllByOrderByCreatedAtDesc(); List<Suggestion> findAllByMemberIdOrderByCreatedAtDesc(Long memberId);}
