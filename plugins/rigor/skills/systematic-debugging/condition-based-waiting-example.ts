/**
 * Condition-based waiting: a complete, self-contained example.
 *
 * The subject under test records a list of typed events per stream. Tests wait
 * for the events they depend on instead of sleeping for a guessed duration.
 * The interfaces below are invented for this example; adapt them to the real
 * subject.
 */

/** One recorded event: a kind and an arbitrary payload. */
export interface StreamEvent {
  type: string;
  data: Record<string, unknown>;
}

/** Anything that can return the current events of a stream. Called afresh on every poll. */
export interface EventSource {
  getEvents(streamId: string): readonly StreamEvent[];
}

const POLL_INTERVAL_MS = 10;
const DEFAULT_TIMEOUT_MS = 5000;

/**
 * Generic poller shared by the helpers below. Evaluates `check` immediately,
 * then every POLL_INTERVAL_MS, and resolves with the first value that is not
 * undefined. Rejects with an Error built by `timeoutMessage` once `timeoutMs`
 * has elapsed. Never resolves with undefined.
 */
function poll<T>(
  check: () => T | undefined,
  timeoutMessage: () => string,
  timeoutMs: number,
): Promise<T> {
  const start = Date.now();
  return new Promise<T>((resolve, reject) => {
    const attempt = (): void => {
      let value: T | undefined;
      try {
        value = check();
      } catch (err) {
        reject(err instanceof Error ? err : new Error(String(err)));
        return;
      }
      if (value !== undefined) {
        resolve(value);
        return;
      }
      if (Date.now() - start >= timeoutMs) {
        reject(new Error(timeoutMessage()));
        return;
      }
      setTimeout(attempt, POLL_INTERVAL_MS);
    };
    attempt();
  });
}

/**
 * Waits for the first event of a given kind on a stream.
 *
 * @param source    the event source, queried on every poll
 * @param streamId  the stream to watch
 * @param eventType the event kind to wait for
 * @param timeoutMs maximum wait in ms (default 5000)
 * @returns the first event of that kind
 * @throws Error naming the kind and the timeout if none appears in time
 *
 * @example const saved = await waitForEvent(recorder, streamId, "saved");
 */
export function waitForEvent(
  source: EventSource,
  streamId: string,
  eventType: string,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<StreamEvent> {
  return poll(
    () => source.getEvents(streamId).find((e) => e.type === eventType),
    () => `Timed out after ${timeoutMs} ms waiting for an event of type "${eventType}"`,
    timeoutMs,
  );
}

/**
 * Waits until a stream holds at least `count` events of a given kind.
 *
 * @param source    the event source, queried on every poll
 * @param streamId  the stream to watch
 * @param eventType the event kind to count
 * @param count     the minimum number of events required
 * @param timeoutMs maximum wait in ms (default 5000)
 * @returns all events of that kind seen at the moment the count was reached
 * @throws Error naming the count, the kind, the timeout and how many were seen
 *
 * @example const results = await waitForEventCount(recorder, streamId, "result", 3);
 */
export function waitForEventCount(
  source: EventSource,
  streamId: string,
  eventType: string,
  count: number,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<StreamEvent[]> {
  let seen = 0;
  return poll(
    () => {
      const matching = source.getEvents(streamId).filter((e) => e.type === eventType);
      seen = matching.length;
      return matching.length >= count ? matching : undefined;
    },
    () =>
      `Timed out after ${timeoutMs} ms waiting for ${count} events of type "${eventType}" ` +
      `(saw ${seen})`,
    timeoutMs,
  );
}

/**
 * Waits for the first event that satisfies a predicate. Use it when the match
 * depends on the payload, not only the kind (for example the result of one
 * specific request id).
 *
 * @param source      the event source, queried on every poll
 * @param streamId    the stream to watch
 * @param predicate   returns true for the event being awaited
 * @param description human-readable description used in the timeout message
 * @param timeoutMs   maximum wait in ms (default 5000)
 * @returns the first matching event
 * @throws Error naming the description and the timeout if none matches in time
 *
 * @example
 * const done = await waitForMatchingEvent(
 *   recorder, streamId,
 *   (e) => e.type === "result" && e.data.requestId === "req-7",
 *   "result for req-7");
 */
export function waitForMatchingEvent(
  source: EventSource,
  streamId: string,
  predicate: (event: StreamEvent) => boolean,
  description: string,
  timeoutMs: number = DEFAULT_TIMEOUT_MS,
): Promise<StreamEvent> {
  return poll(
    () => source.getEvents(streamId).find(predicate),
    () => `Timed out after ${timeoutMs} ms waiting for: ${description}`,
    timeoutMs,
  );
}

/*
 * Usage in a test: cancelling a batch of uploads.
 *
 * Before (fails at random: the sleeps are guesses):
 *
 *   it("reports a result for every cancelled upload", async () => {
 *     const streamId = uploader.startBatch(["a.bin", "b.bin", "c.bin"]);
 *     await sleep(300);              // hope all three uploads have started
 *     uploader.cancel(streamId);
 *     await sleep(200);              // hope the results have arrived
 *     const results = recorder.getEvents(streamId).filter((e) => e.type === "upload-result");
 *     expect(results).toHaveLength(3);
 *   });
 *
 * After (reliable: waits for what the assertion depends on):
 *
 *   it("reports a result for every cancelled upload", async () => {
 *     const streamId = uploader.startBatch(["a.bin", "b.bin", "c.bin"]);
 *     await waitForEventCount(recorder, streamId, "upload-started", 3);
 *     uploader.cancel(streamId);
 *     const results = await waitForEventCount(recorder, streamId, "upload-result", 3);
 *     expect(results).toHaveLength(3);
 *   });
 */
