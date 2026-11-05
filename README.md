<img src=./PoeditCopilot.png width=256 />

# Poedit Copilot

A copilot software for editing localized **MO/PO** files.<br>
It integrates most commonly used functions, and can realize the functions of importing, comparing, editing, and exporting entries.<br>
In addition, **Poedit Copilot** also provides LLM API to assist in translation.

> [!CAUTION]
> Automatic update feature has introduced in version 0.11.4. If you are running an older version, please manually download the latest release as soon as possible.

***
## Feature
- Decode and encode the MO and PO files
- Compare changes between new and old files
- Easier-to-use editor UI interface
- AI translation based on API
- Semi-automatic update
***

## Usage
The software contains two windows, **User interface** and **Log**. Normally you can operate in UI and monitor the software in Log.

To start a new project, load the MO files in the order of the top buttons. Once the loading progress is completed, the button will turn green.

The software will automatically compare the old and new entries and list the status.
- **New** - New entry
- **Modified** - Changed entry
- **Deleted** - Deleted entry
- **Normal** - No change

After AI translation finishes, translated entries are prefixed with `[AI]`. Review the result and click **Pass** (or press **Ctrl+Enter**) to accept it; accepting finalizes the entry exactly like a manual edit — **Status** becomes `Saved` and its color changes — and the **Action** column additionally shows `Passed`. If you need to make changes, click **Edit** button. The **Pass** button is available only for entries that have a completed AI translation waiting for review.

- Failed AI requests are retried automatically with a short backoff. If all retries fail, no error text is written into the entry; run AI translation again to retry it.
- Whitespace-only sources (for example a single space) are not sent to the API; the target keeps exactly the same whitespace and the entry is finalized automatically, so formatting entries are never lost.
- Use the **File >> Save** function to temporarily save the project.
- Modify the metadata of the translated file in **Translate >> Metadata**.
- If you need to use the AI translation function, add API key in **Translate >> AI Translate**.
- Set **Base URL** in **Translate >> AI Translate** to your OpenAI compatible endpoint, for example `https://api.deepseek.com`. The app appends `/chat/completions` automatically.
- Set **Source Language** and **Target Language** in **Translate >> AI Translate**. The target language is used for AI translation.

After all the work is done, click the last button to export.

## Supported API
- OpenAI compatible services (OpenAI, DeepSeek, OpenRouter, local servers, ...)

## To be done
- Optimize the cache function to improve translation quality
- Set work dir and auto-detect folder's structure
- ...
