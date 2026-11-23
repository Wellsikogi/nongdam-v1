# 1단계: Build Stage (Java 25)
FROM eclipse-temurin:25-jdk-alpine AS builder
WORKDIR /app
COPY gradlew build.gradle* settings.gradle* ./
COPY gradle gradle
COPY src src
RUN chmod +x ./gradlew && ./gradlew clean bootJar -x test

# 2단계: Run Stage (Java 25 경량 런타임)
FROM eclipse-temurin:25-jre-alpine
WORKDIR /app
ENV TZ=Asia/Seoul
COPY --from=builder /app/build/libs/*.jar app.jar

EXPOSE 8080
ENTRYPOINT ["java", "-jar", "app.jar"]
