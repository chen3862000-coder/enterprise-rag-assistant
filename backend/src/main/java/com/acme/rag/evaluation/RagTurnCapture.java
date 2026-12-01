package com.acme.rag.evaluation;

import java.util.List;
import java.util.Map;

/**
 * Ephemeral backend-neutral capture; source text is emitted only by an explicit local eval run.
 *
 * @param schemaVersion capture contract version consumed by the Python DeepEval runner
 * @param backend backend identifier; Java and Python reports are always run separately
 * @param caseId reviewer-approved case ID
 * @param datasetVersion answer suite version for this turn
 * @param input test question
 * @param actualOutput final answer after the backend's citation filtering
 * @param groundingStatus backend disposition after evidence and citation checks
 * @param answerProvider answer-generation provider, not the judge provider
 * @param answerModel answer-generation model ID, not the judge model ID
 * @param answerPromptTokens provider-reported input token count, when available
 * @param answerCompletionTokens provider-reported output token count, when available
 * @param retrievalConfiguration effective non-secret retrieval settings
 * @param promptContext exact evidence wrapper supplied to answer generation
 * @param retrievalContext ordered post-gate source chunks supplied to generation
 * @param citations request-local citation IDs resolved by the backend
 * @param retrievalDurationMs retrieval stage duration
 * @param generationDurationMs answer generation stage duration
 * @param totalDurationMs complete local capture duration
 */
public record RagTurnCapture(
        String schemaVersion,
        String backend,
        String caseId,
        String datasetVersion,
        String input,
        String actualOutput,
        String groundingStatus,
        String answerProvider,
        String answerModel,
        Integer answerPromptTokens,
        Integer answerCompletionTokens,
        Map<String, Object> retrievalConfiguration,
        String promptContext,
        List<CapturedContext> retrievalContext,
        List<String> citations,
        long retrievalDurationMs,
        long generationDurationMs,
        long totalDurationMs) {
    public RagTurnCapture {
        retrievalConfiguration = Map.copyOf(retrievalConfiguration);
        retrievalContext = List.copyOf(retrievalContext);
        citations = List.copyOf(citations);
    }

    /** Returns the same capture enriched with immutable run-level retrieval configuration. */
    public RagTurnCapture withRetrievalConfiguration(Map<String, Object> configuration) {
        return new RagTurnCapture(schemaVersion, backend, caseId, datasetVersion, input, actualOutput,
                groundingStatus, answerProvider, answerModel, answerPromptTokens, answerCompletionTokens,
                configuration, promptContext, retrievalContext, citations, retrievalDurationMs,
                generationDurationMs, totalDurationMs);
    }

    /** One source chunk actually admitted to the model context after SQL ACL filtering and the evidence gate. */
    public record CapturedContext(String citationId, String sourceDocumentId, int documentVersion,
                                  String chunkId, String section, String text) { }
}
