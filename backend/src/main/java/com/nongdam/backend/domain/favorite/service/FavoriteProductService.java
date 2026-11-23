package com.nongdam.backend.domain.favorite.service;

import com.nongdam.backend.domain.favorite.dto.FavoriteProductResponse;
import com.nongdam.backend.domain.favorite.entity.FavoriteProduct;
import com.nongdam.backend.domain.favorite.repository.FavoriteProductRepository;
import com.nongdam.backend.domain.member.entity.Member;
import com.nongdam.backend.domain.member.repository.MemberRepository;
import com.nongdam.backend.domain.price.entity.Product;
import com.nongdam.backend.domain.price.repository.ProductRepository;
import lombok.RequiredArgsConstructor;
import org.springframework.http.HttpStatus;
import org.springframework.security.core.Authentication;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.web.server.ResponseStatusException;

import java.util.List;

@Service
@RequiredArgsConstructor
@Transactional(readOnly = true)
public class FavoriteProductService {
    private final FavoriteProductRepository favoriteProducts;
    private final MemberRepository members;
    private final ProductRepository products;

    public List<FavoriteProductResponse> list(Authentication authentication) {
        Member member = current(authentication);
        return favoriteProducts.findAllByMemberIdOrderByCreatedAtDesc(member.getId())
                .stream().map(FavoriteProductResponse::from).toList();
    }

    @Transactional
    public FavoriteProductResponse add(Long productId, Authentication authentication) {
        Member member = current(authentication);
        return favoriteProducts.findByMemberIdAndProductId(member.getId(), productId)
                .map(FavoriteProductResponse::from)
                .orElseGet(() -> {
                    Product product = product(productId);
                    return FavoriteProductResponse.from(favoriteProducts.save(
                            FavoriteProduct.builder().member(member).product(product).build()));
                });
    }

    @Transactional
    public void remove(Long productId, Authentication authentication) {
        Member member = current(authentication);
        favoriteProducts.findByMemberIdAndProductId(member.getId(), productId)
                .ifPresent(favoriteProducts::delete);
    }

    public boolean exists(Long productId, Authentication authentication) {
        return favoriteProducts.existsByMemberIdAndProductId(current(authentication).getId(), productId);
    }

    private Product product(Long id) {
        return products.findById(id).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.NOT_FOUND, "품목을 찾을 수 없습니다."));
    }

    private Member current(Authentication authentication) {
        if (authentication == null || !(authentication.getPrincipal() instanceof Long memberId)) {
            throw new ResponseStatusException(HttpStatus.UNAUTHORIZED, "로그인이 필요합니다.");
        }
        return members.findById(memberId).orElseThrow(() ->
                new ResponseStatusException(HttpStatus.UNAUTHORIZED, "회원 정보를 찾을 수 없습니다."));
    }
}
