# Security and execution limits

Submitted source is untrusted. This project routes browser submissions through a fixed Docker runner; it does not execute them in the FastAPI process and has no in-process fallback when Docker is missing.

## Request and execution flow

- The ASGI middleware limits the complete `POST /api/submissions` body to 256 KiB before JSON parsing, including requests without a usable `Content-Length` header. Pydantic rejects unexpected fields and limits source code to 32 KiB of UTF-8 data.
- The API accepts a test-suite slug and source. The exercise function name and official case inputs are resolved from server-owned catalog records. Expected values are retained in the backend comparison path and are not sent to the submitted function.
- The Docker image and command options are fixed by server configuration. The configured image is `python-code-evaluator-execution:3.14.7-v2`; the Dockerfile pins its Python 3.14.7 slim Bookworm base image by digest and uses a non-root image user.
- Within the container, a trusted supervisor starts a fresh Python child for each case. Submitted stdout and stderr go to separate bounded files. A distinct trusted adapter owns the case protocol; it validates the child process exit and bounded return-value data before the supervisor forms its structured response. The backend validates that response and independently compares the returned value with the official expected value.

Process separation protects the trusted result channel from ordinary submission writes, but it is not a complete security boundary. The submitted program controls its own return value; a returned value is not proof of intent or correctness beyond the backend's comparison.

## Fixed controls in the current source

The runner's Docker command applies these restrictions:

- `--network none` disables container network access.
- UID/GID `10001:10001` runs the container as a non-root user.
- `--read-only` makes the container root filesystem read-only; `/tmp` is the restricted writable tmpfs (`16 MiB`, `noexec`, `nosuid`, `nodev`, mode `0700`).
- Memory and swap are each capped at `128 MiB`; CPU is capped at `0.5`; process count is capped at `32`.
- All Linux capabilities are dropped, `no-new-privileges` is set, and the open-file limit is `64`.
- No host path, project directory, database, credential, or Docker socket is mounted.
- Each run has a 30-second runner deadline. Each case has a 2-second child deadline and CPU/file/core/open-file limits. Source size, case count, total input, per-case input, per-case stdio/result, worker response, and outer container stdout/stderr are bounded in code.
- The runner uses argument-array subprocess calls with fixed settings, captures output while enforcing byte caps, and attempts forced container removal in `finally`. If Docker reports a failed removal, it checks whether the uniquely named container remains. Cleanup failures are logged without returning Docker's raw output; inability to confirm cleanup is treated as an infrastructure failure when no earlier execution error takes precedence.
- Worker output is parsed against strict response schemas and checked for expected case numbering and statuses. Missing, malformed, oversized, or unexpected responses cannot be counted as a passing result.

The backend response avoids exposing Docker CLI output, environment data, host paths, or internal exception details. Evaluation reports intentionally store the submitted source and actual returned values so the local user can review prior attempts. Treat the local database and report API accordingly.

## Scope and limitations

- Docker isolation reduces risk; it is not an absolute security boundary. Kernel/runtime vulnerabilities, configuration mistakes, resource contention, and denial-of-service behavior remain possible.
- This application is intended for local, single-user use. Authentication, multi-user authorization, tenant separation, public deployment controls, and service monitoring are not implemented.
- A lease expiry identifies an overdue evaluation, not proof its original process has ended. Recovery marks it interrupted and never reruns code, but a late original process can still exist until its process/container ends. Conditional owner/status updates prevent it from replacing an already recovered report.
- The 120-second lease is calibrated for the current bounded runner and local workload. Host suspension or future runtime changes can make it too short.
- Docker daemon and database failures can still interrupt a request or leave an evaluation marked running until its lease expires and recovery runs.
- A public service for hostile code would need a separately managed isolation service, stronger process and tenant separation, resource monitoring, hardened host configuration, operational recovery, and an independent security review. This repository does not claim production-grade hostile-code isolation.
- The legacy CLI executes registered functions in-process. It is only for trusted project code and is not covered by the Docker restrictions.

Do not expose the local API to the public internet or use it as a multi-user code execution service without a separate security design and review.
