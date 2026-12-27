import assert from "node:assert/strict";
import test from "node:test";

import { dedupeClarifyingMessages, friendlyError } from "./utils.js";

test("keeps a repeated assistant question when the user has replied", () => {
  const question = { role: "assistant", content: "What kind of food?" };
  const userReply = { role: "user", content: "Chicken biryani" };
  const messages = [question, userReply, question];

  assert.deepEqual(dedupeClarifyingMessages(messages), messages);
});

test("removes duplicate assistant questions without an intervening user turn", () => {
  const question = { role: "assistant", content: "What kind of food?" };

  assert.deepEqual(
    dedupeClarifyingMessages([question, question]),
    [question],
  );
});

test("confirmation mismatch tells the user to refresh the preview", () => {
  assert.equal(
    friendlyError(new Error("Confirmation does not match the current preview.")),
    "This preview changed. Refresh it before placing the order.",
  );
});
