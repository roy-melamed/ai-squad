[AI Squad](../README.md) / Projects / 01

# URL Shortener API

> This page is about the first squad, which built the API. Since December 2026 [AI Squad V2](https://github.com/roy-melamed/ai-squad-v2) works on the project. The [current state](https://github.com/roy-melamed/url-shortener-api/tree/stage#readme) is on the `stage` branch.

**Built end to end by AI Squad, with Roy Melamed as the human product owner.** The agents wrote the application code, tests and technical documentation. Roy set the goals, narrowed the MVP, reviewed evidence and authorized the private demo.

[Source](https://github.com/roy-melamed/url-shortener-api) · [API contract](https://github.com/roy-melamed/url-shortener-api/blob/main/tests/contract/openapi.json) · [Test suite](https://github.com/roy-melamed/url-shortener-api/tree/main/tests) · [Reviewed baseline](https://github.com/roy-melamed/url-shortener-api/commit/f726beb6fa0e9c2dd279fb9541c038ed1de21114)

## Follow one link

A verified owner submits a destination. The API reserves a short code, persists the link in PostgreSQL, and returns the short URL. Opening it returns a redirect. The example below uses a fictional origin and code.

```http
POST /v1/links HTTP/1.1
Content-Type: application/json
Authorization: Bearer <owner-api-key>

{"destinationUrl":"https://example.com/guide"}
```

Selected fields from the `201 Created` response

```json
{"slug":"r7Qk2Lm","shortUrl":"https://short.example/r7Qk2Lm"}
```

```http
GET /r7Qk2Lm HTTP/1.1

HTTP/1.1 302 Found
Location: https://example.com/guide
Cache-Control: no-store
```

## The engineering trail

| Decision | What to inspect |
| --- | --- |
| Reserve a slug and create the link in a transaction | [Creation implementation](https://github.com/roy-melamed/url-shortener-api/pull/30) and [PostgreSQL store](https://github.com/roy-melamed/url-shortener-api/blob/main/src/links/postgres-create-store.ts) |
| Make the feature reachable in the shipped HTTP runtime | [Follow-up correction](https://github.com/roy-melamed/url-shortener-api/pull/31) and [HTTP integration tests](https://github.com/roy-melamed/url-shortener-api/blob/main/tests/integration/link-creation-http.test.ts) |
| Let an owner disable an existing link | [Link management](https://github.com/roy-melamed/url-shortener-api/pull/39) and [redirect behavior](https://github.com/roy-melamed/url-shortener-api/pull/40) |
| Make contract drift visible in review | [OpenAPI snapshots](https://github.com/roy-melamed/url-shortener-api/pull/46) and [CI workflow](https://github.com/roy-melamed/url-shortener-api/blob/main/.github/workflows/ci.yml) |

The first two changes explain why the team separates implementation from verification. A working creation service still needed to be wired into the HTTP entry points. The follow-up changed what a client could actually call.

## Who did what

| Participant | Responsibility |
| --- | --- |
| Roy, product owner | Defined the product, chose a smaller demonstration scope, reviewed acceptance evidence and approved a private deployment. |
| Michael, coordinator | Tracked dependencies and handed work between roles. |
| Jim, planner | Turned product decisions into requirements and acceptance criteria. |
| Dwight, architect and reviewer | Reviewed the design, exact changes and operating package. |
| Ryan, developer | Implemented features, added tests and submitted changes. |
| Pam, verifier | Checked the running API independently and recorded the observed results. |

The original setup used Herdr, OpenCode, Jira and GitHub. Codex also helped operate and troubleshoot the private demo. The [portable toolkit](../README.md) grew out of that workflow. Its sample worker simulates the protocol so visitors can try it without access to the original systems.

## What ran

The private demonstration used TypeScript, Fastify and a dedicated PostgreSQL database on an ARM64 Oracle VM. The service returned `200` for health and readiness, rejected anonymous creation with `401`, created a link with `201`, redirected with `302` and returned `404` for an unknown code. The same link survived an application restart and a full demo-service restart. A local backup was restored into an isolated database and compared with the source records.

The public artifacts are the code, contracts, reviews and tests. The live instance is private. Human acceptance and permission to release to production are separate decisions.
