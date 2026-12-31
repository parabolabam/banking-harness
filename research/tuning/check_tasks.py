"""Check the own tasks against the pinned simulated bank. Calls no model."""
import json
import unittest

from own_tasks import CASES, CONTROL, TUNE

from tau2.data_model.message import AssistantMessage, ToolCall, ToolMessage, UserMessage
from tau2.data_model.tasks import Task
from tau2.domains.banking_knowledge.environment import get_db, get_environment, get_knowledge_base
from tau2.evaluator.evaluator_env import EnvironmentEvaluator


def environment(task):
    env = get_environment(retrieval_variant="bm25", task=task)
    env.set_state(task.initial_state.initialization_data, None, [])
    return env


def replay(task, actions):
    """Run the actions as a dialog and grade it with the upstream evaluator."""
    env, messages, outputs = environment(task), [], []
    for n, a in enumerate(actions):
        call = ToolCall(id=str(n), name=a.name, arguments=a.arguments, requestor=a.requestor)
        kind = AssistantMessage if a.requestor == "assistant" else UserMessage
        role = "assistant" if a.requestor == "assistant" else "user"
        reply = env.get_response(call)
        messages += [kind(role=role, content=None, tool_calls=[call]), reply]
        outputs.append((a.name, reply.content))
    reward = EnvironmentEvaluator.calculate_reward(
        lambda **kw: get_environment(retrieval_variant="bm25", task=task), task, messages).reward
    return reward, outputs


class OwnTasks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tasks = {c.id: Task.model_validate(c.build()) for c in CASES}

    def test_split(self):
        self.assertEqual([c.split for c in CASES], [TUNE] * 20 + [CONTROL] * 10)
        self.assertEqual(len(self.tasks), 30)

    def test_customers_are_new(self):
        db = get_db()
        ids, names = set(db.users.data), {u["name"] for u in db.users.data.values()}
        for c in CASES:
            self.assertNotIn(c.uid, ids)
            self.assertNotIn(c.name, names)
        self.assertEqual(len({c.uid for c in CASES}), 30)

    def test_initial_data_extends_the_bank(self):
        base = get_db().model_dump()
        for c in CASES:
            state = environment(self.tasks[c.id]).tools.db.model_dump()
            for table, rows in c.data.items():
                self.assertEqual(len(state[table]["data"]), len(base[table]["data"]) + len(rows))

    def test_expected_actions_pass_without_errors(self):
        for id, task in self.tasks.items():
            with self.subTest(id):
                reward, outputs = replay(task, task.evaluation_criteria.actions)
                for name, text in outputs:
                    self.assertFalse(text.startswith(("Error", "Failed")), f"{name}: {text}")
                self.assertEqual(reward, 1.0)

    def test_doing_nothing_fails(self):
        for id, task in self.tasks.items():
            with self.subTest(id):
                self.assertEqual(replay(task, [])[0], 1.0 if id == "own_30" else 0.0)

    def test_each_missing_write_fails(self):
        for id, task in self.tasks.items():
            actions = task.evaluation_criteria.actions
            for n, a in enumerate(actions):
                if a.name != "unlock_discoverable_agent_tool":
                    with self.subTest(id, dropped=a.name, n=n):
                        kept = actions[:n] + actions[n + 1:]
                        self.assertEqual(replay(task, kept)[0], 0.0)


if __name__ == "__main__":
    unittest.main()
