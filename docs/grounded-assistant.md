# T97: grounded buyer questions with Groq

The React map question box and the buyer's general Ask PropClue dialog share one Python service. The general dialog is available in the page header on buyer/visitor pages; on a project page it scopes questions to that published project. Both support typed questions, browser voice recognition, answer playback and source links. The older Streamlit UI is unchanged.

## Grounding contract

1. Python retrieves current public PropClue data from the same buyer catalogue/publication overlay used by Search and project pages, plus locality pipeline facts with recorded source/method metadata. Drafts, inactive listings, hidden price fields, builder leads, account email/phone, documents and signed storage URLs are not added to the model context. Source IDs and generated/sample labels travel with values.
2. Retrieval bounds the context to 100 facts and 18 KB. It prioritizes named records and includes affordable, stronger recorded connectivity/lifestyle and nearby work-pin candidates. This is bounded retrieval, not an exhaustive database analysis; answers must not be read as a complete market ranking. Adding a city, area or project name improves specificity. A missing detail means absent from the retrieved/supplied data, not proof that it does not exist elsewhere.
3. Groq interprets the natural-language question and returns a strict JSON selection of evidence IDs plus missing-data flags. The ID list is constrained to facts actually supplied. The default is `openai/gpt-oss-20b`, served through Groq's API (not the OpenAI API). The model does not return user-visible prose, new numbers, SQL or executable tools.
4. Python validates the selection, looks up the original values and builds the displayed/spoken answer from those values. Every fact names its source and method. Unknown IDs, extra generated prose/numbers, malformed JSON and truncated responses are rejected. No fallback to the old keyword answers is disguised as an LLM answer.
5. With no relevant evidence, the answer says **Not available in the supplied PropClue data**. Partial answers identify missing details. RERA numbers are recorded references, not title clearances; bank names are listed banks, not approval letters. Lifestyle/connectivity scores are not substituted for crime, schools or actual metro distances. Generated estimates remain labelled.

A work pin is used only to calculate explicitly labelled straight-line distance in Python. Exact work-pin coordinates and the rest of the buyer profile are not passed to Groq. The model does receive the user's question and selected public source records. Browser recognition may use the browser vendor's speech service. Microphone permission, a supported browser and HTTPS (or localhost) are required; unsupported/denied microphone access retains typed input. Voice answers can be stopped and speech/recognition is cancelled when the box closes. Physical microphone/speaker behavior still depends on the browser/device; automated tests simulate those APIs.

## Server configuration

The supplied key has been saved only in the ignored repository-root `.env.local` for this local setup. It is not in React, tests, output documents or tracked source. The service reads server environment variables first and then that local file. The file is not automatically shipped to the VM. Rotate a key shared in chat before production use.

For deployment, create `/etc/propclue-demo/llm.env` from `deploy/gcp/llm.env.example`:

```dotenv
GROQ_API_KEY=<server-side Groq key>
GROQ_MODEL=openai/gpt-oss-20b
```

Keep permissions `640` and owner `root:propclue-demo`. The updated API systemd configuration loads this optional file after the other environment files. Deploy both Python and the React build, install requirements, then restart `propclue-demo-api`. Do not set a browser-visible `VITE_GROQ_API_KEY`. An environment-variable value overrides the local file, so update/remove an old exported key if authentication fails after a rotation.

The backend uses HTTPS to the fixed Groq chat-completion endpoint, bounded output and request timeout, three simultaneous calls per API process, and twelve questions per client address per minute per process. Keep the existing reverse-proxy limits in front of the API. Multiple workers have independent limits. Provider quota/authentication/network errors are shown as service errors, rather than fabricated answers or false missing-data claims. No server-side conversation history is stored. Each turn is a standalone question; ask with the project/area name rather than relying on earlier pronouns.

For an explicitly configured offline catalogue demo, project and locality evidence comes from
the bundled snapshot without probing an unconfigured pipeline database. Snapshot provenance
and generated-data labels remain attached. An explicitly configured pipeline takes precedence.
Locality facts are fetched after city/project scope is applied. Pipeline database connection
and pool waits are bounded to three seconds rather than the operating system's TCP timeout.

## Verification

The supplied key authenticated successfully and the configured model was available. Live checks using an explicitly synthetic verification fixture selected the supplied price fact and declined an absent crime-rate figure. No account or lead data was sent in that verification.

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_grounded_assistant
cd web
npm test
npm run build
```

Python tests cover both routes, exact value/source rendering, missing/partial data, rejecting invented IDs/prose/numbers, provider errors, limits, published-only content and price redaction. React tests cover typed questions, source navigation, map focus, voice input/readback, cleanup, denial and unsupported-browser fallback. Browser voice tests use simulated speech APIs; live provider calls are separate from the automated suite.

Official references: [Groq structured output](https://console.groq.com/docs/structured-outputs), [Groq models](https://console.groq.com/docs/models), [browser speech recognition](https://developer.mozilla.org/en-US/docs/Web/API/SpeechRecognition), [browser speech synthesis](https://developer.mozilla.org/en-US/docs/Web/API/SpeechSynthesis).
