<!-- Ask, step 1 (app/llm/ask.py _question_prompt): the last line of the question's message, after the chat so far,
     past mistakes, the profile's words, today's date and the question. -->
Extract this new question as a structured query, resolving it against the conversation above if it references something earlier (e.g. a follow-up like "what about last month?" or "and just food?").
