package com.nongdam.backend.global.config;

import org.springframework.boot.jackson.autoconfigure.JsonMapperBuilderCustomizer;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import tools.jackson.core.JsonParser;
import tools.jackson.databind.DeserializationContext;
import tools.jackson.databind.deser.jdk.StringDeserializer;
import tools.jackson.databind.deser.std.StdScalarDeserializer;
import tools.jackson.databind.module.SimpleModule;

/**
 * 요청 JSON 의 문자열 값을 앞뒤 공백을 떼고 읽는다.
 *
 * 화면은 trim 한 값을 검사하는데 서버는 원문을 검사해서, "  공백닉  " 같은 닉네임이 그대로
 * 저장되고 제목 "a"+공백 9개가 10자 규칙을 통과했다. DTO 마다 trim 을 넣는 대신 역직렬화
 * 단계에서 한 번에 처리한다. @RequestBody 와 multipart 의 JSON 파트가 모두 이 매퍼를 쓴다.
 *
 * 비밀번호도 같이 다듬어진다. 규칙(PasswordPolicy)이 공백을 허용하지 않아 새 비밀번호에는
 * 영향이 없고, 로그인 때 실수로 붙은 앞뒤 공백만 걸러지는 셈이다.
 *
 * strip() 을 쓰는 이유: trim() 은 전각 공백(U+3000)을 공백으로 보지 않는데, 한글 입력기에서
 * 종종 섞여 들어온다.
 */
@Configuration
public class JacksonConfig {

    @Bean
    public JsonMapperBuilderCustomizer trimStringValues() {
        SimpleModule module = new SimpleModule("trim-string-values");
        module.addDeserializer(String.class, new TrimmingStringDeserializer());
        return builder -> builder.addModule(module);
    }

    static final class TrimmingStringDeserializer extends StdScalarDeserializer<String> {

        TrimmingStringDeserializer() {
            super(String.class);
        }

        @Override
        public String deserialize(JsonParser parser, DeserializationContext context) {
            String value = StringDeserializer.instance.deserialize(parser, context);
            return value == null ? null : value.strip();
        }
    }
}
