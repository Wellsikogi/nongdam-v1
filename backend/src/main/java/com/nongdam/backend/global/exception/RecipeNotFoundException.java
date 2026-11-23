package com.nongdam.backend.global.exception;

public class RecipeNotFoundException extends RuntimeException {
    public RecipeNotFoundException(Long recipeId) {
        super("레시피를 찾을 수 없습니다. recipeId=" + recipeId);
    }
}
