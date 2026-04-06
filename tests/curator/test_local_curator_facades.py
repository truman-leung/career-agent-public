import unittest


class LocalCuratorFacadeContractTest(unittest.TestCase):
    def test_public_facades_preserve_curator_symbols(self) -> None:
        import career_agent.local_curator as local_curator
        import career_agent.local_curator_discovery as discovery
        import career_agent.local_curator_recovery as recovery
        import career_agent.local_curator_routing as routing
        import career_agent.local_curator_runtime as runtime
        import career_agent.local_curator_traces as traces

        self.assertTrue(hasattr(local_curator, "LocalCuratorBackend"))
        self.assertTrue(hasattr(local_curator, "run_local_curator"))
        self.assertTrue(hasattr(local_curator, "load_machine_l0_rules"))
        self.assertTrue(hasattr(runtime, "LocalCuratorRuntimeMixin"))
        self.assertTrue(hasattr(discovery, "LocalCuratorDiscoveryMixin"))
        self.assertTrue(hasattr(discovery, "DISCOVERY_REPLAN_PLANNER_BYPASS_REASONS"))
        self.assertTrue(hasattr(routing, "LocalCuratorRoutingMixin"))
        self.assertTrue(hasattr(recovery, "LocalCuratorRecoveryMixin"))
        self.assertTrue(hasattr(traces, "_record_llm_metrics"))
        self.assertTrue(hasattr(traces, "_write_packet_traces"))


if __name__ == "__main__":
    unittest.main()
