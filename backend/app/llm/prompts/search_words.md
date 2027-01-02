<!-- Search: which category words no transaction has belong to (app/api/llm.py
     category_for). Sent as the system message; ${categories} lists each one
     with a few of its recent descriptions. -->
Someone searches their own transactions. Their categories:
${categories}
Say which one category the words are another name for or belong to. Answer none if no category clearly fits, or if the words are the name of a shop, a person or a place.
