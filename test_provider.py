import json
import unittest
from unittest.mock import patch, MagicMock

from provider import Provider

NAME = 'qwen3:4b'
DIGEST = '359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7'
TAGS = {'models': [{'name': NAME, 'digest': DIGEST}]}
CHAT = dict(model=NAME, message={'content': '{}'}, done=True,
            prompt_eval_count=14, eval_count=2)


def reply(data, code=200):
    response = MagicMock(status=code, length=0)
    response.read.return_value = data if isinstance(data, bytes) else json.dumps(data).encode()
    return response


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.http = self.enterContext(patch('provider.HTTPConnection'))
        self.conn = self.http.return_value

    def queue(self, *responses):
        self.conn.getresponse.side_effect = responses

    def test_chat(self):
        self.queue(reply(TAGS), reply(TAGS), reply(CHAT), reply(TAGS))
        p = Provider(NAME)
        self.assertEqual(p.digest, DIGEST)
        value = p.ask('prompt', 42)
        self.assertGreaterEqual(value.pop('seconds'), 0.)
        self.assertEqual(value, dict(raw='{}', input=14, output=2))
        for call in self.http.call_args_list:
            self.assertEqual(call.args, ('127.0.0.1', 11434))
            self.assertLessEqual(call.kwargs['timeout'], 120)
        calls = self.conn.request.call_args_list
        self.assertEqual([c.args[:2] for c in calls],
                         [('GET','/api/tags')]*2 + [('POST','/api/chat'), ('GET','/api/tags')])
        data = json.loads(calls[2].kwargs['body'])
        self.assertEqual(data['messages'], [{'role':'user','content':'prompt'}])
        self.assertFalse(data['stream'] or data['think'] or data.get('tools'))
        self.assertEqual(data['options'], dict(temperature=0, seed=42, num_predict=512, num_ctx=8192))
        self.assertEqual(set(data['format']['required']), {'run','write'})
        self.assertEqual(data['format']['properties']['write']['additionalProperties'],
                         {'type':['string','null']})

    def test_local_weights(self):
        with self.assertRaises(ValueError):
            Provider('qwen3:4b-cloud')
        self.http.assert_not_called()
        wrong = {'models':[dict(name=NAME,digest='a'*64)]}
        self.queue(reply(wrong), reply(TAGS), reply(wrong), reply(TAGS), reply(CHAT), reply(wrong))
        with self.assertRaises(ValueError):
            Provider(NAME)
        p = Provider(NAME)
        for _ in range(2):
            with self.assertRaises(ValueError):
                p.ask('test', 3)

    def test_bad_responses(self):
        for bad in [reply({},302), reply(b'x'*(2**20+1)), reply(b'{'),
                    reply([]), reply(dict(CHAT, model='other')), reply(dict(CHAT,done=False)),
                    reply(dict(CHAT,eval_count=513)), reply(dict(CHAT,prompt_eval_count=True)),
                    reply(dict(CHAT,message={'content':'','tool_calls':[1]}))]:
            self.queue(reply(TAGS), reply(TAGS), bad, reply(TAGS))
            with self.assertRaises((ValueError,OSError)):
                Provider(NAME).ask('x', 2)

    def test_prompt_bound(self):
        self.queue(reply(TAGS))
        with self.assertRaises(ValueError):
            Provider(NAME).ask('a'*1000000, 1)
        self.assertEqual(self.conn.request.call_count, 1)

    def test_unreplayable_content(self):
        bad=dict(CHAT,message={'content':'a'*65537})
        self.queue(reply(TAGS),reply(TAGS),reply(bad),reply(TAGS))
        with self.assertRaises(ValueError):
            Provider(NAME).ask('prompt',42)
