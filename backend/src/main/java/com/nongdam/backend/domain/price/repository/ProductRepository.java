package com.nongdam.backend.domain.price.repository;

import com.nongdam.backend.domain.price.entity.Product;
import org.springframework.data.jpa.repository.JpaRepository;

import java.util.List;
import java.util.Optional;

public interface ProductRepository extends JpaRepository<Product, Long> {

    List<Product> findAllByIsActiveTrueOrderByNameAsc();

    Optional<Product> findByProductCode(String productCode);
}
