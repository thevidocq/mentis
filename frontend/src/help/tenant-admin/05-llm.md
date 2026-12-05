# LLM and testing answers

## Choose the LLM

**LLM** in the left menu chooses which AI model writes the answers about your customer. The Super Admin decides, for each customer, whether Tenant Admins may change it: if not, the page only shows the model in use.

- **LLM for answers**: *Platform default* uses the model chosen by the Super Admin. Pick another one from the list if your customer needs it, for example an internal model (gpt-oss, Ollama) when documents must not reach a cloud provider.
- **Fallback when it fails**: used only if the first model does not respond. Leave it on *None*, or pick an internal one, if the customer's data must stay internal.

- **Model that checks the answers**: the model that re-reads each answer against its sources (level 2). By default the platform's checker, or your customer's own LLM when you chose one above, so its data stays with that provider.
- **Model that plans the searches**: after the first search, it reads the passages found and searches again for what is still missing, up to 3 times, so an answer can join two documents (the host in the inventory, the rule for its kind in the FAQ). By default the platform's search planner, or your customer's own LLM when you chose one above, else the model that writes the answer. It sees the same passages as the model that answers, never other customers' documents.
- **Search planning**: when the planner runs. **Automatic** (the usual platform default): only when the first search is not conclusive, so simple questions cost less. **Always**: for every question (higher cost). **Off**: answers from the first search only; questions joining two documents may not be answered. **Automatic** and **Always** also search for what a first draft says is not documented (up to 2 rounds, see the Chat help); **Off** does not. Leave **Platform default** unless a customer's documentation needs otherwise. When the Super Admin chooses the models of your customer, you see this setting but cannot change it.

The list shows the models added by the Super Admin (name and model). Users see the model's own name under each answer (for example *Claude Sonnet 5.5*), not the name of the entry in the list.

## Answer check

When an answer does not match its sources:

- **Show a warning** (recommended): the User sees the answer with what may not match the sources underlined (pointing at the underline, or tapping it, shows which level found what), plus one summary line under the answer.
- **Hide the answer**: the answer is checked before it is shown; if it fails, it is written again once, then replaced by *Not found*. Answers take a second or two longer. Hidden answers are kept for audit, never shown.
- **Don't check with a model**: only level 1 runs (contacts, times and codes compared with the sources, no model, no cost).

You can change this even when the Super Admin chooses the models of your customer.

### Max check tokens

How long the checking model's reply may be, for each group of up to 10 statements (long answers are checked in several groups). Empty: 2500, or the checking model's own **Max answer tokens** if higher; enough for most models. Raise it (for example to 6000) when answers often show **Check not available** and the logs say the check was *cut at the token limit* or *empty*: reasoning models such as gpt-oss spend part of the limit thinking before they reply. Like the mode, you can change it even when the Super Admin chooses the models.

When a check cannot run, Mentis tries once more; the reason is written in the logs (`docker compose logs api | grep -i check`): *cut at the token limit*, *empty answer (stop: refusal)*, *timed out*, and so on.

## Usage

Below the choice, **Usage, last 30 days** shows the questions about the customer chosen in the selector and the tokens used, per model.

## Test what Users get

**Chat** in the left menu opens the chat on your own customers only. Use it to check that a new document version answers as expected. Your chats are private.

The **Suggested follow-up questions** and **Include the General Knowledge Base** options in **Settings** change the answers immediately.
