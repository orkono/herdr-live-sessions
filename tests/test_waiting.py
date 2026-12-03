import unittest

from herdr_live.waiting import is_waiting

ASK_USER = """⏺ I need a decision before running the migration.

 ☐ Run

Shall I run the migration now?

❯ 1. Evet, çalıştır (Önerilen)
  2. Hayır, bekle
  3. Type something.

Enter to select · ↑/↓ to navigate · Esc to cancel
"""

USAGE_LIMIT = """What do you want to do?

❯ 1. Stop and wait for limit to reset
  2. Upgrade your plan

Enter to confirm · Esc to cancel
"""

PERMISSION = """ Bash command

   rm -rf build

 Do you want to proceed?
 ❯ 1. Yes
   2. Yes, and don't ask again for rm commands
   3. No, and tell Claude what to do differently (esc)

 Esc to cancel · Tab to amend
"""

IDLE_PROMPT = """⏺ Done. The tests pass.

────────────────────────────────
❯ 
────────────────────────────────
  ⏵⏵ auto mode on (shift+tab to cycle)
"""

QUOTED_IN_CHAT = """⏺ Claude's prompts look like "Do you want to proceed?" followed by
  ❯ 1. Yes and a footer "Esc to cancel". This is only an explanation.
""" + "\n".join(f"line {i}" for i in range(30)) + """
────────────────────────────────
❯ 
────────────────────────────────
"""


class IsWaitingTest(unittest.TestCase):
    def test_ask_user_question_is_waiting(self):
        self.assertTrue(is_waiting(ASK_USER))

    def test_usage_limit_choice_is_waiting(self):
        self.assertTrue(is_waiting(USAGE_LIMIT))

    def test_permission_prompt_is_waiting(self):
        self.assertTrue(is_waiting(PERMISSION))

    def test_idle_prompt_is_not_waiting(self):
        self.assertFalse(is_waiting(IDLE_PROMPT))

    def test_prompt_text_quoted_higher_up_is_not_waiting(self):
        self.assertFalse(is_waiting(QUOTED_IN_CHAT))

    def test_empty_text_is_not_waiting(self):
        self.assertFalse(is_waiting(""))
