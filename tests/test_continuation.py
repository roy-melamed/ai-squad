import tempfile
import unittest
from pathlib import Path
from ai_squad.continuation import confirmed, next_leg, returned
from ai_squad.cycle import Readback
from ai_squad.reconcile import (Change, Confirmation, Eligibility, IssueIdentity,
    Operation, ProjectIdentity, Reconciler, SessionIdentity)


class TestReturn(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = ProjectIdentity("site","project","repo",tmp.name)
        self.db = Reconciler(Path(tmp.name)/"db",self.p)
        self.item = IssueIdentity(self.p,"task")
        self.who = SessionIdentity(self.p,"coordinator","session")
        self.receipts = {}
        self.db.intake(None,"a",[Change("first",self.item,"a","reconcile","open")])

    def leg(self, source, result="completed", action="reconcile", generation="", finish=True):
        rev = self.db.cursor()
        event = "first" if rev == "a" else "second"
        job = self.db.reserve(Operation(self.item,action,rev,generation),event=event,
                              target=self.who,approval="prd",expected_source=source)
        self.assertTrue(self.db.deliver(job,lambda _:Eligibility(self.who,"prd",source),lambda _:None))
        if finish:
            receipt = Readback("turn"+job.id,"ack",result)
            self.receipts[job.id] = receipt
            for method, value in ((self.db.confirm_receipt,"ack"),(self.db.confirm_completion,result)):
                self.assertTrue(method(Confirmation(job.id,self.who,receipt.turn,value),lambda *_:True))
        return job

    def setup_return(self, value="ROUTE/proof", assessment="assessment"):
        a = self.leg("reply/1/2/3",value)
        b = self.leg("disposition/ROUTE/"+a.id+"/"+a.expected_source,action="tracker-return",generation=a.id)
        self.db.intake("a","b",[Change("second",self.item,"b","reconcile","open")])
        self.leg(assessment)
        return b

    def test_restart_native_drift_and_ambiguity(self):
        parent = self.setup_return()
        self.db = Reconciler(self.db.path,self.p)
        chain = returned(self.db,"task","b")
        self.assertTrue(confirmed(chain,lambda j:self.receipts[j.id]))
        self.assertIsNone(returned(self.db,"task","new"))
        self.receipts.pop(parent.id)
        self.assertFalse(confirmed(chain,lambda j:self.receipts.get(j.id)))
        self.leg("new",action="continue",generation=parent.id+"/coordinate",finish=False)
        self.assertIsNone(returned(self.db,"task","b"))

    def test_no_replay_after_active(self):
        self.setup_return(assessment="active")
        self.assertIsNone(returned(self.db,"task","b"))

    def test_denial(self):
        self.setup_return("HOLD/stop")
        self.assertIsNone(returned(self.db,"task","b"))

    def test_distinct_steps(self):
        self.assertEqual(next_leg(()),"coordinate")
        self.assertEqual(next_leg(("build","built")),"review")
        self.assertEqual(next_leg(("review","blocked")),"report")
        for state in [("stop",),("built",),("build","built","passed","done")]:
            self.assertIsNone(next_leg(state))

    def test_independent_roles_are_not_aliases(self):
        from ai_squad.continuation import independent
        from dataclasses import replace
        c = replace(self.who,terminal="one")
        b = SessionIdentity(self.p,"builder","second","two")
        r = SessionIdentity(self.p,"reviewer","third","three")
        self.assertTrue(independent((c,b,r),c))
        for bad in (replace(r,session=b.session),replace(r,terminal=c.terminal),
                    replace(r,terminal=""),replace(r,role=b.role)):
            self.assertFalse(independent((c,b,bad),c))

    def test_authority_is_exact(self):
        from ai_squad.continuation import Authority
        a = Authority("check","revision","base","offline")
        rules = {"check":"offline"}
        self.assertTrue(a.permits(rules,("revision","base")))
        self.assertFalse(a.permits(rules,("changed","base")))
        self.assertFalse(a.permits(rules,("revision","changed")))
        self.assertFalse(a.permits({"check":"live"},("revision","base")))
        self.assertFalse(a.permits({"run":"offline"},("revision","base")))

    def test_rework_requires_review_and_coordinator_and_stops_after_one_correction(self):
        rejected = ("build", "built", "blocked")
        self.assertEqual(next_leg(rejected), "report")
        self.assertIsNone(next_leg(rejected + ("stop",)))
        self.assertIsNone(next_leg(("build", "blocked", "correct")))
        self.assertIsNone(next_leg(("review", "blocked", "correct")))
        authorized = rejected + ("correct",)
        self.assertEqual(next_leg(authorized), "correct")
        self.assertEqual(next_leg(authorized + ("built",)), "recheck")
        self.assertEqual(next_leg(authorized + ("blocked",)), "reconcile")
        for verdict in ("blocked", "passed"):
            result = authorized + ("built", verdict)
            self.assertEqual(next_leg(result), "reconcile")
            self.assertIsNone(next_leg(result + ("correct",)))
