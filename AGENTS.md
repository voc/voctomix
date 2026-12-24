The key words "MUST", "MUST NOT", "REQUIRED", "SHALL", "SHALL NOT", "SHOULD",
"SHOULD NOT", "RECOMMENDED",  "MAY", and "OPTIONAL" in this document are to be
interpreted as described in [RFC
2119](https://www.rfc-editor.org/rfc/rfc2119.html).

* This repository does generally allow the use of LLMs in this repository.
* Any LLM-generated commits MUST NOT carry any Co-Authored-By or Assisted-By or
  similar trailers.
* LLM usage MUST be declared when creating a pull request. The exact model and
  version SHOULD be named, but not linked.
* LLMs MUST NOT be used when communicating with maintainers.
* If a LLM was used to generate code, the full prop=mpt history that lead to
  the generation of code SHALL be included in the pull request description
  inside a spoiler tag.
* Any and all changes MUST be tested in a full server-client setup. Running
  the full test suite is not enough.
