package com.acme.rag.evaluation;

import edu.umd.cs.findbugs.annotations.SuppressFBWarnings;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

/** Validates the hash-bound content approval separately from per-run execution approval. */
@Component
public final class AnswerQualitySignoffValidator {
    private static final String SUITE_RESOURCE = "evals/answer-quality-draft-v1.jsonl";
    private static final String SIGNOFF_RESOURCE = "evals/answer-quality-signoff-v1.json";
    private static final String DEFERRED_STATUS = "DEFERRED_NOT_ENGLISH_V1";
    private final ObjectMapper mapper;

    @SuppressFBWarnings(value = "EI_EXPOSE_REP2", justification = "The shared Spring ObjectMapper is private and never exposed")
    public AnswerQualitySignoffValidator(ObjectMapper mapper) {
        this.mapper = mapper;
    }

    /** Returns the approved IDs after validating suite hash, reviewer metadata, and deferred IDs. */
    public Set<String> approvedIds(List<AnswerQualityScenario> cases) {
        AnswerQualitySuiteApproval signoff = loadSignoff();
        validateMetadata(signoff, fileName(Path.of(SUITE_RESOURCE)), suiteSha256());
        validateCaseAccounting(cases, signoff);
        return Set.copyOf(signoff.approvedCaseIds());
    }

    /** Validates an external sealed suite and its separate sign-off artifact. */
    public Set<String> approvedIds(List<AnswerQualityScenario> cases, Path suitePath, Path signoffPath) {
        return approvedIds(cases, suitePath, signoffPath,
                suitePath.resolveSibling("corpus-manifest-candidate.json"));
    }

    /** Validates signed review, suite bytes, and the separately pinned verified corpus manifest. */
    public Set<String> approvedIds(List<AnswerQualityScenario> cases, Path suitePath, Path signoffPath,
                                   Path corpusManifestPath) {
        AnswerQualitySuiteApproval signoff = loadSignoff(signoffPath);
        validateMetadata(signoff, fileName(suitePath), suiteSha256(suitePath));
        if ("reviewed-evaluation-custody-v1".equals(signoff.schemaVersion())) {
            validateCorpusManifest(corpusManifestPath, signoff.corpusManifestSha256(), signoff.datasetVersion());
        }
        validateCaseAccounting(cases, signoff);
        return Set.copyOf(signoff.approvedCaseIds());
    }

    /** Returns the hash bound into a custody attestation, validating the verified corpus state. */
    public String corpusManifestSha256(Path signoffPath, Path corpusManifestPath) {
        AnswerQualitySuiteApproval signoff = loadSignoff(signoffPath);
        if (!"reviewed-evaluation-custody-v1".equals(signoff.schemaVersion())) {
            return "";
        }
        validateCorpusManifest(corpusManifestPath, signoff.corpusManifestSha256(), signoff.datasetVersion());
        return signoff.corpusManifestSha256();
    }

    /** Hashes the exact classpath JSONL bytes for approval and run-fingerprint generation. */
    public String suiteSha256() {
        try (InputStream stream = new ClassPathResource(SUITE_RESOURCE).getInputStream()) {
            return digest(stream.readAllBytes());
        } catch (IOException | NoSuchAlgorithmException exception) {
            throw new IllegalStateException("Unable to fingerprint answer-quality suite", exception);
        }
    }

    /** Hashes the bundled sign-off so per-run approval is bound to the exact sidecar bytes. */
    public String signoffSha256() {
        try (InputStream stream = new ClassPathResource(SIGNOFF_RESOURCE).getInputStream()) {
            return digest(stream.readAllBytes());
        } catch (IOException | NoSuchAlgorithmException exception) {
            throw new IllegalStateException("Unable to fingerprint answer-quality suite sign-off", exception);
        }
    }

    /** Hashes an external suite file for a run-specific approval fingerprint. */
    public String suiteSha256(Path path) {
        try {
            return digest(Files.readAllBytes(path));
        } catch (IOException | NoSuchAlgorithmException exception) {
            throw new IllegalStateException("Unable to fingerprint answer-quality suite", exception);
        }
    }

    /** Hashes a private sign-off sidecar without exposing its contents in logs or manifests. */
    public String signoffSha256(Path path) {
        try {
            return digest(Files.readAllBytes(path));
        } catch (IOException | NoSuchAlgorithmException exception) {
            throw new IllegalStateException("Unable to fingerprint answer-quality suite sign-off", exception);
        }
    }

    private AnswerQualitySuiteApproval loadSignoff() {
        try (InputStream stream = new ClassPathResource(SIGNOFF_RESOURCE).getInputStream()) {
            return mapper.readValue(stream, AnswerQualitySuiteApproval.class);
        } catch (IOException | JacksonException exception) {
            throw new IllegalStateException("Unable to load answer-quality suite sign-off", exception);
        }
    }

    private AnswerQualitySuiteApproval loadSignoff(Path path) {
        try (InputStream stream = Files.newInputStream(path)) {
            return mapper.readValue(stream, AnswerQualitySuiteApproval.class);
        } catch (IOException | JacksonException exception) {
            throw new IllegalStateException("Unable to load sealed answer-quality suite sign-off", exception);
        }
    }

    private static String digest(byte[] bytes) throws NoSuchAlgorithmException {
        return java.util.HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256").digest(bytes));
    }

    private static void validateMetadata(AnswerQualitySuiteApproval signoff, String suiteName, String suiteHash) {
        boolean custody = "reviewed-evaluation-custody-v1".equals(signoff.schemaVersion());
        boolean validSchema = custody || "answer-quality-signoff-v1".equals(signoff.schemaVersion());
        boolean validReviewer = custody
                ? !isMissing(signoff.custodian()) && !isMissing(signoff.reviewer())
                : !isMissing(signoff.approvedBy());
        boolean validDataset = !custody || (!isMissing(signoff.datasetVersion())
                && !isMissing(signoff.corpusManifestSha256()));
        boolean invalid = !validSchema
                || !suiteName.equals(fileName(signoff.suitePath()))
                || !"suite-content-only".equals(signoff.approvalScope())
                || signoff.liveEvaluationApproved()
                || !suiteHash.equals(signoff.suiteSha256())
                || !validReviewer || !validDataset || isMissing(signoff.approvedAt());
        if (invalid) {
            throw new IllegalStateException("Answer-quality suite changed or sign-off metadata is invalid");
        }
    }

    private void validateCorpusManifest(Path path, String expectedHash, String expectedDatasetVersion) {
        try {
            String actualHash = digest(Files.readAllBytes(path));
            Map<?, ?> manifest;
            try (InputStream stream = Files.newInputStream(path)) {
                manifest = mapper.readValue(stream, Map.class);
            }
            if (!expectedHash.equals(actualHash)
                    || !Boolean.TRUE.equals(manifest.get("runtimeSnapshotVerified"))
                    || !Boolean.TRUE.equals(manifest.get("deepSeekProcessingApproved"))
                    || !expectedDatasetVersion.equals(manifest.get("datasetVersion"))) {
                throw new IllegalStateException("Corpus manifest is unverified or differs from custody attestation");
            }
        } catch (IOException | NoSuchAlgorithmException | JacksonException exception) {
            throw new IllegalStateException("Unable to validate hash-bound corpus manifest", exception);
        }
    }

    private static void validateCaseAccounting(List<AnswerQualityScenario> cases,
                                               AnswerQualitySuiteApproval signoff) {
        Set<String> allIds = cases.stream().map(AnswerQualityScenario::draftId)
                .collect(java.util.stream.Collectors.toSet());
        Set<String> approvedIds = new HashSet<>(signoff.approvedCaseIds());
        Set<String> deferredIds = new HashSet<>(signoff.deferredCaseIds());
        Set<String> datasetDeferred = cases.stream()
                .filter(scenario -> DEFERRED_STATUS.equals(scenario.reviewStatus()))
                .map(AnswerQualityScenario::draftId).collect(java.util.stream.Collectors.toSet());
        if (approvedIds.size() != signoff.approvedCaseIds().size()
                || deferredIds.size() != signoff.deferredCaseIds().size()) {
            throw new IllegalStateException("Answer-quality sign-off contains duplicate case IDs");
        }
        boolean duplicateIds = allIds.size() != cases.size();
        Set<String> accountedFor = new HashSet<>(approvedIds);
        accountedFor.addAll(deferredIds);
        if (duplicateIds || !accountedFor.equals(allIds) || !java.util.Collections.disjoint(approvedIds, deferredIds)
                || !deferredIds.equals(datasetDeferred)) {
            throw new IllegalStateException("Answer-quality sign-off case IDs do not match the suite");
        }
    }

    private static boolean isMissing(String value) {
        return value == null || value.isBlank();
    }

    private static String fileName(Path path) {
        Path fileName = path == null ? null : path.getFileName();
        return fileName == null ? "" : fileName.toString();
    }

    private static String fileName(String value) {
        return isMissing(value) ? "" : fileName(Path.of(value));
    }
}
