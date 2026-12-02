# LLM usage

**LLM usage** shows, for the chosen period, one row per customer and AI model:

- **Questions**: questions asked, split into **Answered**, **Not found** and **Errors**.
- **Tokens in** and **Tokens out**: what the model consumed.
- **Avg time**: how long the model took to answer.
- **Est. cost**.

"Not found" questions appear with LLM *none*: when the documents do not cover a question, the model is not called and costs nothing.

Side calls have rows of their own, counted in tokens and cost but not as questions (their question columns show **—**): **<model> · answer check** (level 2 of the answer check) **<model> · integration lookups** (the short call that chooses which tickets, devices or alerts to read, in chats with integrations chosen with `#`) and **<model> · search planning** (the calls that search for what the first passages lack, one row per question, up to 3 calls).

## Cost

The cost uses the prices you set on each provider in **AI providers** (**Price input** and **Price output**, in USD per million tokens). Leave them empty for internal models: the cost then shows **—**. Prices are not fetched automatically, so check your provider's price list. A provider keeps its history and prices when it is renamed. Questions that failed because no model answered are listed as **none (error)**; those with no passage to answer from as **none (not found)**.

## Where the numbers come from

They are computed from the chat events in **Logs**, so they go back as far as the log retention period. A deleted customer keeps its rows, as *<name> (deleted)*. Tenant Admins see the figures of the customer chosen in the selector on their **LLM** page, without costs.
