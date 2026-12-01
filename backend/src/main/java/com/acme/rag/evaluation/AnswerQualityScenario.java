package com.acme.rag.evaluation;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import java.util.List;

/**
 * One single-turn answer-quality label; the separate hash-bound sign-off controls capture eligibility.
 *
 * @param schemaVersion suite contract version used by offline loaders
 * @param draftId stable test-case identifier shared by captures and reports
 * @param sourceScenarioIds related deterministic retrieval cases, not a relevance score
 * @param category stakeholder-facing test slice
 * @param language response-language label; absent legacy values default to English
 * @param reviewStatus label-review state; the hash-bound sign-off separately selects runnable cases
 * @param user fixed server-mapped demo identity, never a request-supplied role
 * @param input user question sent through the backend
 * @param expectedDisposition whether the reviewed contract expects an answer or abstention
 * @param expectedOutput flexible reference answer or approved abstention wording
 * @param requiredFacts factual points expected in an answerable response
 * @param mustNotClaim prohibited claims used for review and later rubric expansion
 * @param expectedCitationSources source document IDs supporting the reviewed reference
 */
@JsonIgnoreProperties(ignoreUnknown = true)
public record AnswerQualityScenario(
        String schemaVersion,
        String draftId,
        List<String> sourceScenarioIds,
        String category,
        String language,
        String reviewStatus,
        String user,
        String input,
        String expectedDisposition,
        String expectedOutput,
        List<String> requiredFacts,
        List<String> mustNotClaim,
        List<String> expectedCitationSources) {
    public AnswerQualityScenario {
        language = language == null ? "en" : language;
        sourceScenarioIds = List.copyOf(sourceScenarioIds);
        requiredFacts = List.copyOf(requiredFacts);
        mustNotClaim = List.copyOf(mustNotClaim);
        expectedCitationSources = List.copyOf(expectedCitationSources);
    }
}
