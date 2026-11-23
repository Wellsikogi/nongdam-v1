package com.nongdam.backend.domain.suggestion.controller;
import com.nongdam.backend.domain.suggestion.dto.*; import com.nongdam.backend.domain.suggestion.service.SuggestionService; import jakarta.validation.Valid; import lombok.RequiredArgsConstructor; import org.springframework.http.*; import org.springframework.security.core.Authentication; import org.springframework.web.bind.annotation.*; import java.util.*;
@RestController @RequestMapping("/api/v1/suggestions") @RequiredArgsConstructor public class SuggestionController{
 private final SuggestionService service;
 @GetMapping public List<SuggestionResponse> list(Authentication a){return service.list(a);}
 @GetMapping("/{id}") public SuggestionResponse get(@PathVariable Long id,Authentication a){return service.get(id,a);}
 @PostMapping public ResponseEntity<SuggestionResponse> create(@Valid @RequestBody SuggestionRequest r,Authentication a){return ResponseEntity.status(HttpStatus.CREATED).body(service.create(r,a));}
 @PatchMapping("/{id}") public SuggestionResponse update(@PathVariable Long id,@Valid @RequestBody SuggestionRequest r,Authentication a){return service.update(id,r,a);}
 @PatchMapping("/{id}/status") public SuggestionResponse status(@PathVariable Long id,@Valid @RequestBody SuggestionStatusRequest r,Authentication a){return service.status(id,r.getStatus(),a);}
 @DeleteMapping("/{id}") public ResponseEntity<Void> delete(@PathVariable Long id,Authentication a){service.delete(id,a);return ResponseEntity.noContent().build();}
 @GetMapping("/{id}/comments") public List<SuggestionCommentResponse> comments(@PathVariable Long id,Authentication a){return service.listComments(id,a);}
 @PostMapping("/{id}/comments") public ResponseEntity<SuggestionCommentResponse> comment(@PathVariable Long id,@Valid @RequestBody SuggestionCommentRequest r,Authentication a){return ResponseEntity.status(HttpStatus.CREATED).body(service.comment(id,r,a));}
 @PatchMapping("/comments/{commentId}") public SuggestionCommentResponse updateComment(@PathVariable Long commentId,@Valid @RequestBody SuggestionCommentRequest r,Authentication a){return service.updateComment(commentId,r,a);}
 @DeleteMapping("/comments/{commentId}") public ResponseEntity<Void> deleteComment(@PathVariable Long commentId,Authentication a){service.deleteComment(commentId,a);return ResponseEntity.noContent().build();}
}
