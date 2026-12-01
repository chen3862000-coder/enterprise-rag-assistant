package com.acme.rag.evaluation;

import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.Map;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;

/** Projects effective, non-secret application settings into every local answer capture. */
@Component
public final class EvaluationCaptureMetadata {
    private final Environment environment;

    public EvaluationCaptureMetadata(Environment environment) {
        this.environment = environment;
    }

    /** Returns retrieval settings and the forced deterministic planner mode without secrets. */
    public Map<String, Object> retrievalConfiguration() {
        Map<String, Object> settings = new LinkedHashMap<>();
        settings.put("embeddingModelId", value("app.ingestion.embedding-model-id", "nomic-embed-text"));
        settings.put("embeddingDimensions", integer("app.ingestion.embedding-dimensions", 768));
        settings.put("candidateDepth", integer("app.retrieval.candidate-depth", 10));
        settings.put("fusedDepth", integer("app.retrieval.fused-depth", 8));
        settings.put("rrfConstant", integer("app.retrieval.rrf-constant", 60));
        settings.put("minimumVectorSimilarity", decimal("app.retrieval.minimum-vector-similarity", 0.35));
        settings.put("minimumKeywordScore", decimal("app.retrieval.minimum-keyword-score", 0.0005));
        settings.put("maximumContextCharacters", integer("app.retrieval.max-context-characters", 12000));
        settings.put("queryPlannerExecutionMode", "DETERMINISTIC");
        settings.put("ingestionWorkerEnabled", ingestionWorkerEnabled());
        settings.put("syntheticSeedEnabled", seedEnabled());
        settings.put("gatePolicy", "shared-runtime-evidence-gate");
        return Collections.unmodifiableMap(settings);
    }

    /** Returns provider-independent answer model metadata for the run approval plan. */
    public Map<String, String> answerModel() {
        Map<String, String> model = new LinkedHashMap<>();
        String provider = value("spring.ai.model.chat", "none");
        model.put("provider", provider);
        model.put("model", "none".equalsIgnoreCase(provider)
                ? "none" : value("spring.ai.deepseek.chat.model", "deepseek-chat"));
        return Collections.unmodifiableMap(model);
    }

    /** Exposes whether a local capture would compete with background ingestion work. */
    public boolean ingestionWorkerEnabled() {
        return environment.getProperty("app.ingestion.worker-enabled", Boolean.class, true);
    }

    /** Indicates whether application startup would mutate the seeded corpus. */
    public boolean seedEnabled() {
        return environment.getProperty("app.seed.enabled", Boolean.class, false);
    }

    private String value(String key, String fallback) {
        return environment.getProperty(key, fallback);
    }

    private int integer(String key, int fallback) {
        return environment.getProperty(key, Integer.class, fallback);
    }

    private double decimal(String key, double fallback) {
        return environment.getProperty(key, Double.class, fallback);
    }
}
