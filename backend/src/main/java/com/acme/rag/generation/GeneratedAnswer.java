package com.acme.rag.generation;

/**
 * Answer text with provider-reported token counts when the configured chat API supplies usage metadata.
 *
 * @param text user-visible generated text
 * @param promptTokens provider-reported input tokens, or {@code null} when unavailable
 * @param completionTokens provider-reported output tokens, or {@code null} when unavailable
 */
public record GeneratedAnswer(String text, Integer promptTokens, Integer completionTokens) { }
