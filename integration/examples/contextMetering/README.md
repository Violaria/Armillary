# Context metering configuration

Publish instance vllmLocal@2 with expected revision 1, binding esmeralda@2 with expected revision 1, and recipe metered@1 with expected revision 0. The recipe retains looped@1 permissions, system prompt and Skills; only its main model binding selects the new instance. Existing Sessions retain their snapshots.

`contextMeter: vllm-tokenize` enables authenticated `/tokenize` requests to the same configured instance before generation. `utf8Estimate` (also the omitted default) preserves the generic UTF-8 estimate. Tokenizer failures do not silently downgrade. The binding retains the operator's 131072-token limit even if the backend reports 262144.

Create a new Session with metered@1 to try precise measurement. Both clients show last-request input, output reservation, effective limit and remaining input space. These values are observations of the request, not of an unsent draft. Summary compression is not implemented by this package.
