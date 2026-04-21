# syntax=docker/dockerfile:1.6

FROM gradle:8.10.2-jdk17 AS build
WORKDIR /workspace

# Verify Java is available
RUN java -version && javac -version

# Install git and Maven for cloning and building ProLeap
RUN apt-get update && apt-get install -y git maven && rm -rf /var/lib/apt/lists/*

# Build ProLeap COBOL parser from source using Maven
# Add retry logic for network issues and increase timeout
RUN git clone --depth 1 https://github.com/uwol/proleap-cobol-parser.git /tmp/proleap && \
    cd /tmp/proleap && \
    mvn clean install -DskipTests \
        -Dmaven.wagon.http.retryHandler.count=5 \
        -Dmaven.wagon.httpconnectionManager.ttlSeconds=120 \
        -Dmaven.wagon.http.readTimeout=300000 \
        -Dmaven.wagon.http.connectionTimeout=300000 || \
    (echo "First attempt failed, retrying..." && \
     sleep 5 && \
     mvn clean install -DskipTests \
         -Dmaven.wagon.http.retryHandler.count=5 \
         -Dmaven.wagon.httpconnectionManager.ttlSeconds=120 \
         -Dmaven.wagon.http.readTimeout=300000 \
         -Dmaven.wagon.http.connectionTimeout=300000) && \
    rm -rf /tmp/proleap

# Copy build-related files from gradle-config folder to workspace root
COPY gradle-config/gradlew gradlew
COPY gradle-config/gradlew.bat gradlew.bat
COPY gradle-config/gradle gradle
COPY gradle-config/build.gradle build.gradle
COPY gradle-config/settings.gradle settings.gradle
COPY src ./src

# Make gradlew executable and ensure Unix line endings
RUN chmod +x gradlew && \
    sed -i 's/\r$//' gradlew

RUN ./gradlew --no-daemon clean build -x test
RUN ./gradlew --no-daemon installDist

FROM eclipse-temurin:17-jre-jammy AS runtime
WORKDIR /app

# Verify Java runtime is available
RUN java -version

COPY --from=build /workspace/build/install/backend-engine-cbl-java/ ./

ENTRYPOINT ["./bin/backend-engine-cbl-java"]
CMD ["--help"]

