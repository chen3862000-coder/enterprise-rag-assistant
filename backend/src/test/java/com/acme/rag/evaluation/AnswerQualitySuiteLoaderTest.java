package com.acme.rag.evaluation;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.util.HexFormat;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import tools.jackson.databind.ObjectMapper;

class AnswerQualitySuiteLoaderTest {
    @TempDir
    Path temporaryDirectory;

    @Test
    void loadsHashSignedEnglishCasesWithoutApprovingLiveExecution() {
        ObjectMapper mapper = new ObjectMapper();
        AnswerQualitySuiteLoader loader = new AnswerQualitySuiteLoader(
                mapper, new AnswerQualitySignoffValidator(mapper));

        assertThat(loader.loadForReview()).hasSize(16);
        assertThat(loader.loadApproved()).hasSize(15).allMatch(scenario -> "en".equals(scenario.language()));
    }

    @Test
    void loadsExternalSuiteOnlyWithMatchingHashBoundSidecar() throws Exception {
        ObjectMapper mapper = new ObjectMapper();
        AnswerQualitySuiteLoader loader = new AnswerQualitySuiteLoader(
                mapper, new AnswerQualitySignoffValidator(mapper));
        Path suitePath = temporaryDirectory.resolve("sealed.jsonl");
        Path signoffPath = temporaryDirectory.resolve("sealed-signoff.json");
        String suiteRow = mapper.writeValueAsString(scenarioRow());
        byte[] suiteBytes = (suiteRow + "\n").getBytes(StandardCharsets.UTF_8);
        Files.write(suitePath, suiteBytes);
        Files.writeString(signoffPath, mapper.writeValueAsString(signoff(suiteBytes)));

        assertThat(loader.loadForReview(suitePath)).hasSize(1);
        assertThat(loader.loadApproved(suitePath, signoffPath))
                .singleElement().extracting(AnswerQualityScenario::schemaVersion)
                .isEqualTo("answer-quality-blind-v1");

        Files.writeString(suitePath, suiteRow + " ");
        assertThatThrownBy(() -> loader.loadApproved(suitePath, signoffPath))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("changed");
    }

    @Test
    void custodyAttestationPinsReviewedSuiteAndVerifiedCorpusManifest() throws Exception {
        ObjectMapper mapper = new ObjectMapper();
        AnswerQualitySuiteLoader loader = new AnswerQualitySuiteLoader(
                mapper, new AnswerQualitySignoffValidator(mapper));
        Path suitePath = temporaryDirectory.resolve("holdout.jsonl");
        Path signoffPath = temporaryDirectory.resolve("holdout-signoff.json");
        Path manifestPath = temporaryDirectory.resolve("corpus-manifest.json");
        byte[] suiteBytes = (mapper.writeValueAsString(scenarioRow()) + "\n")
                .getBytes(StandardCharsets.UTF_8);
        byte[] manifestBytes = ("{\"datasetVersion\":\"answer-quality-blind-v1\","
                + "\"runtimeSnapshotVerified\":true,\"deepSeekProcessingApproved\":true}")
                .getBytes(StandardCharsets.UTF_8);
        Files.write(suitePath, suiteBytes);
        Files.write(manifestPath, manifestBytes);
        Files.writeString(signoffPath, mapper.writeValueAsString(custodyAttestation(
                suiteBytes, manifestBytes)));

        assertThat(loader.loadApproved(suitePath, signoffPath, manifestPath)).hasSize(1);

        Files.writeString(manifestPath, "{\"runtimeSnapshotVerified\":false}");
        assertThatThrownBy(() -> loader.loadApproved(suitePath, signoffPath, manifestPath))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("Corpus manifest");
    }

    private static Map<String, Object> scenarioRow() {
        return Map.ofEntries(
                Map.entry("schemaVersion", "answer-quality-blind-v1"),
                Map.entry("draftId", "blind-001"),
                Map.entry("sourceScenarioIds", List.of()),
                Map.entry("category", "FACT_LOOKUP"),
                Map.entry("language", "en"),
                Map.entry("reviewStatus", "PILOT_DRAFT"),
                Map.entry("user", "alice"),
                Map.entry("input", "Question"),
                Map.entry("expectedDisposition", "ANSWER"),
                Map.entry("expectedOutput", "Answer"),
                Map.entry("requiredFacts", List.of("fact")),
                Map.entry("mustNotClaim", List.of()),
                Map.entry("expectedCitationSources", List.of("doc-public-product-overview")));
    }

    private static Map<String, Object> signoff(byte[] suiteBytes) throws Exception {
        String digest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(suiteBytes));
        return Map.of(
                "schemaVersion", "answer-quality-signoff-v1",
                "suitePath", "sealed.jsonl",
                "suiteSha256", digest,
                "approvedBy", "test reviewer",
                "approvedAt", "2026-12-01",
                "approvalScope", "suite-content-only",
                "approvedCaseIds", List.of("blind-001"),
                "deferredCaseIds", List.of(),
                "liveEvaluationApproved", false);
    }

    private static Map<String, Object> custodyAttestation(byte[] suiteBytes, byte[] manifestBytes)
            throws Exception {
        String suiteDigest = HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(suiteBytes));
        String manifestDigest = HexFormat.of().formatHex(
                MessageDigest.getInstance("SHA-256").digest(manifestBytes));
        return Map.ofEntries(
                Map.entry("schemaVersion", "reviewed-evaluation-custody-v1"),
                Map.entry("datasetVersion", "answer-quality-blind-v1"),
                Map.entry("suitePath", "holdout.jsonl"),
                Map.entry("suiteSha256", suiteDigest),
                Map.entry("custodian", "repository owner"),
                Map.entry("reviewer", "repository owner"),
                Map.entry("approvedAt", "2026-12-01"),
                Map.entry("approvedCaseIds", List.of("blind-001")),
                Map.entry("deferredCaseIds", List.of()),
                Map.entry("approvalScope", "suite-content-only"),
                Map.entry("liveEvaluationApproved", false),
                Map.entry("corpusManifestSha256", manifestDigest));
    }
}
