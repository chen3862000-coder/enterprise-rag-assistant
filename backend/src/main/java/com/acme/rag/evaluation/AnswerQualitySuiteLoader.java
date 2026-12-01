package com.acme.rag.evaluation;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import org.springframework.core.io.ClassPathResource;
import org.springframework.stereotype.Component;
import edu.umd.cs.findbugs.annotations.SuppressFBWarnings;
import tools.jackson.core.JacksonException;
import tools.jackson.databind.ObjectMapper;

/** Loads the shared answer-quality JSONL and validates its separate content-signoff manifest. */
@Component
public final class AnswerQualitySuiteLoader {
    private static final String RESOURCE = "evals/answer-quality-draft-v1.jsonl";
    private final ObjectMapper mapper;
    private final AnswerQualitySignoffValidator signoffs;

    @SuppressFBWarnings(value = "EI_EXPOSE_REP2", justification = "The shared Spring ObjectMapper is private and never exposed")
    public AnswerQualitySuiteLoader(ObjectMapper mapper, AnswerQualitySignoffValidator signoffs) {
        this.mapper = mapper;
        this.signoffs = signoffs;
    }

    /** Returns the English cases covered by the exact hash-bound content sign-off manifest. */
    public List<AnswerQualityScenario> loadApproved() {
        List<AnswerQualityScenario> cases = loadAll();
        return approvedCases(cases, signoffs.approvedIds(cases));
    }

    /** Loads externally stored cases only when their separate hash-bound sign-off is valid. */
    public List<AnswerQualityScenario> loadApproved(Path suitePath, Path signoffPath) {
        return loadApproved(suitePath, signoffPath,
                suitePath.resolveSibling("corpus-manifest-candidate.json"));
    }

    /** Loads externally reviewed cases with a hash-bound, verified runtime corpus manifest. */
    public List<AnswerQualityScenario> loadApproved(Path suitePath, Path signoffPath, Path corpusManifestPath) {
        List<AnswerQualityScenario> cases = loadAll(suitePath);
        return approvedCases(cases, signoffs.approvedIds(cases, suitePath, signoffPath, corpusManifestPath));
    }

    private static List<AnswerQualityScenario> approvedCases(
            List<AnswerQualityScenario> cases, Set<String> approvedIds) {
        List<AnswerQualityScenario> active = cases.stream()
                .filter(scenario -> approvedIds.contains(scenario.draftId())).toList();
        if (active.isEmpty()) {
            throw new IllegalStateException("Approved answer-quality suite is empty");
        }
        List<String> nonEnglish = active.stream()
                .filter(scenario -> !"en".equals(scenario.language()))
                .map(AnswerQualityScenario::draftId).toList();
        if (!nonEnglish.isEmpty()) {
            throw new IllegalStateException("English-first suite cannot include non-English cases: " + nonEnglish);
        }
        validateIds(active);
        return active;
    }

    /** Loads the review draft for dry-run reporting without permitting capture or model execution. */
    public List<AnswerQualityScenario> loadForReview() {
        return loadAll();
    }

    /** Loads an external draft for dry-run reporting without permitting capture or model execution. */
    public List<AnswerQualityScenario> loadForReview(Path suitePath) {
        return loadAll(suitePath);
    }

    /** Hashes the exact bundled JSONL bytes so user approval binds to every answer/evidence label. */
    public String sha256() {
        return signoffs.suiteSha256();
    }

    /** Hashes the exact bytes of an external suite for the run-plan fingerprint. */
    public String sha256(Path suitePath) {
        return signoffs.suiteSha256(suitePath);
    }

    /** Hashes the external sign-off file so approval is invalidated by sidecar edits. */
    public String signoffSha256(Path signoffPath) {
        return signoffs.signoffSha256(signoffPath);
    }

    /** Returns the verified corpus hash pinned by a custody attestation, or empty for legacy suites. */
    public String corpusManifestSha256(Path signoffPath, Path corpusManifestPath) {
        return signoffs.corpusManifestSha256(signoffPath, corpusManifestPath);
    }

    /** Hashes the bundled sign-off sidecar for the default capture plan. */
    public String signoffSha256() {
        return signoffs.signoffSha256();
    }

    private List<AnswerQualityScenario> loadAll() {
        try (InputStream stream = new ClassPathResource(RESOURCE).getInputStream();
             BufferedReader reader = new BufferedReader(new InputStreamReader(stream, StandardCharsets.UTF_8))) {
            return readCases(reader);
        } catch (IOException | JacksonException exception) {
            throw new IllegalStateException("Unable to load answer-quality suite", exception);
        }
    }

    private List<AnswerQualityScenario> loadAll(Path suitePath) {
        try (BufferedReader reader = Files.newBufferedReader(suitePath, StandardCharsets.UTF_8)) {
            return readCases(reader);
        } catch (IOException | JacksonException exception) {
            throw new IllegalStateException("Unable to load external answer-quality suite", exception);
        }
    }

    private List<AnswerQualityScenario> readCases(BufferedReader reader) throws IOException {
        List<AnswerQualityScenario> cases = new ArrayList<>();
        String line;
        while ((line = reader.readLine()) != null) {
            if (!line.isBlank()) {
                cases.add(mapper.readValue(line, AnswerQualityScenario.class));
            }
        }
        if (cases.isEmpty()) {
            throw new IllegalStateException("Answer-quality suite is empty");
        }
        validateIds(cases);
        return List.copyOf(cases);
    }

    private static void validateIds(List<AnswerQualityScenario> cases) {
        Set<String> ids = new HashSet<>();
        String schemaVersion = null;
        for (AnswerQualityScenario scenario : cases) {
            validateCaseId(scenario, ids);
            validateRequiredFields(scenario);
            schemaVersion = validateSchemaVersion(scenario, schemaVersion);
        }
    }

    private static String validateSchemaVersion(AnswerQualityScenario scenario, String expectedVersion) {
        if (isMissing(scenario.schemaVersion())
                || (expectedVersion != null && !expectedVersion.equals(scenario.schemaVersion()))) {
            throw new IllegalStateException("Answer-quality suite has missing or inconsistent schema versions");
        }
        return scenario.schemaVersion();
    }

    private static void validateCaseId(AnswerQualityScenario scenario, Set<String> ids) {
        if (isMissing(scenario.draftId()) || !ids.add(scenario.draftId())) {
            throw new IllegalStateException("Answer-quality suite has missing or duplicate case IDs");
        }
    }

    private static void validateRequiredFields(AnswerQualityScenario scenario) {
        if (isMissing(scenario.input()) || isMissing(scenario.expectedOutput())
                || isMissing(scenario.user()) || isMissing(scenario.reviewStatus())) {
            throw new IllegalStateException("Answer-quality case has missing required fields");
        }
    }

    private static boolean isMissing(String value) {
        return value == null || value.isBlank();
    }

}
