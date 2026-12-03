import unittest

import tonight as tn

LEAGUE = {"goals_pg": 3.0, "shots_pg": 28.0}
EVEN = {"off_ratio": 1.0, "def_ratio": 1.0}


class Matchup(unittest.TestCase):
    def test_even_teams_give_the_home_team_the_long_run_home_edge_and_an_average_game(self):
        win, total = tn.matchup(EVEN, EVEN, LEAGUE)
        self.assertAlmostEqual(win, tn.HOME_WIN_RATE)
        self.assertAlmostEqual(total, 6.0)

    def test_home_ice_is_the_same_edge_for_the_visitors_view(self):
        win, _ = tn.matchup(EVEN, EVEN, LEAGUE)
        self.assertAlmostEqual((1 - win) + win, 1.0)
        self.assertGreater(win, 0.5)

    def test_the_stronger_side_is_favored_and_a_better_offense_means_more_goals(self):
        strong = {"off_ratio": 1.2, "def_ratio": 0.9}
        win, total = tn.matchup(strong, EVEN, LEAGUE)
        self.assertGreater(win, tn.HOME_WIN_RATE)
        self.assertGreater(total, 6.0)

    def test_a_visiting_favorite_can_still_be_favored_and_home_ice_narrows_the_gap(self):
        strong = {"off_ratio": 1.2, "def_ratio": 0.9}
        win_when_visiting, _ = tn.matchup(EVEN, strong, LEAGUE)
        win_when_home, _ = tn.matchup(strong, EVEN, LEAGUE)
        self.assertLess(win_when_visiting, 0.5)                       # the visitors are strong enough
        self.assertGreater(win_when_home, 1 - win_when_visiting)      # and the same matchup is better for them at home

    def test_missing_ratings_give_nothing(self):
        self.assertEqual(tn.matchup(None, EVEN, LEAGUE), (None, None))
        self.assertEqual(tn.matchup(EVEN, EVEN, {}), (None, None))


class MissingStars(unittest.TestCase):
    D = [10, 12, 14]   # day-of-month stand-ins for the team's finished games

    def test_games_missed_counts_finished_team_games_after_the_last_appearance(self):
        self.assertEqual(tn.games_missed(14, self.D), 0)
        self.assertEqual(tn.games_missed(12, self.D), 1)
        self.assertEqual(tn.games_missed(9, self.D), 3)
        self.assertEqual(tn.games_missed(None, self.D), 0)         # never played for the team: nothing to say

    def star(self, name, ppg, out=0):
        return {"name": name, "ppg": ppg, "games_out": out}

    def test_a_missing_star_is_listed_as_out_and_the_next_healthy_scorer_takes_his_place(self):
        cands = [self.star("A", 1.5, out=4), self.star("B", 1.2), self.star("C", 1.0), self.star("D", 0.8)]
        shown, out = tn.split_stars(cands)
        self.assertEqual([c["name"] for c in shown], ["B", "C"])
        self.assertEqual([c["name"] for c in out], ["A"])

    def test_a_missing_player_who_would_not_have_made_the_cut_is_not_mentioned(self):
        cands = [self.star("A", 1.5), self.star("B", 1.2), self.star("C", 0.5, out=2)]
        shown, out = tn.split_stars(cands)
        self.assertEqual([c["name"] for c in shown], ["A", "B"])
        self.assertEqual(out, [])

    def test_a_healthy_team_is_unchanged_and_a_team_of_injured_stars_shows_only_the_out_list(self):
        healthy = [self.star("A", 1.5), self.star("B", 1.2), self.star("C", 1.0)]
        self.assertEqual(tn.split_stars(healthy), (healthy[:2], []))
        shown, out = tn.split_stars([self.star("A", 1.5, out=3), self.star("B", 1.2, out=1)])
        self.assertEqual(shown, [])
        self.assertEqual([c["name"] for c in out], ["A", "B"])


class RestEffect(unittest.TestCase):
    GAPS = {"tired": -0.08, "edge": 0.10}

    def test_a_tired_home_team_loses_win_chance(self):
        base, _ = tn.matchup(EVEN, EVEN, LEAGUE)
        tired, _ = tn.matchup(EVEN, EVEN, LEAGUE, "tired", self.GAPS)
        self.assertLess(tired, base)
        self.assertAlmostEqual(tired, 1 / (1 + 2.718281828 ** -(tn.HOME_LOGIT - 0.08 / tn.WIN_RATE_PER_LOGIT)), places=4)

    def test_a_rested_home_team_against_a_back_to_back_gains(self):
        base, _ = tn.matchup(EVEN, EVEN, LEAGUE)
        edge, _ = tn.matchup(EVEN, EVEN, LEAGUE, "edge", self.GAPS)
        self.assertGreater(edge, base)

    def test_normal_both_or_unknown_rest_changes_nothing(self):
        base, _ = tn.matchup(EVEN, EVEN, LEAGUE)
        for kind in ("normal", "both", None):
            self.assertEqual(tn.matchup(EVEN, EVEN, LEAGUE, kind, self.GAPS)[0], base)

    def test_no_measured_effect_changes_nothing(self):
        base, _ = tn.matchup(EVEN, EVEN, LEAGUE)
        self.assertEqual(tn.matchup(EVEN, EVEN, LEAGUE, "tired", None)[0], base)
        self.assertEqual(tn.matchup(EVEN, EVEN, LEAGUE, "tired", {"tired": None})[0], base)

    def test_rest_does_not_move_expected_goals(self):
        _, total = tn.matchup(EVEN, EVEN, LEAGUE)
        self.assertEqual(tn.matchup(EVEN, EVEN, LEAGUE, "tired", self.GAPS)[1], total)


class Score(unittest.TestCase):
    def score(self, **kw):
        args = {"win": 0.5, "total": 6.0, "league_total": 6.0, "odds": None, "star": None, "yours": [], "teams_followed": []}
        return tn.score_game(**{**args, **kw})

    def test_a_toss_up_beats_a_lopsided_game(self):
        close = self.score(win=0.51)
        lopsided = self.score(win=0.80)
        self.assertGreater(close["score"], lopsided["score"])
        self.assertTrue(any("Toss-up" in r for r in close["reasons"]))
        self.assertFalse(any("Toss-up" in r for r in lopsided["reasons"]))

    def test_more_goals_than_average_add_points_fewer_do_not_subtract(self):
        base = self.score()
        high = self.score(total=7.0)
        low = self.score(total=5.0)
        self.assertGreater(high["score"], base["score"])
        self.assertEqual(low["score"], base["score"])
        self.assertTrue(any("High-scoring" in r for r in high["reasons"]))

    def test_stakes_need_both_teams_in_the_race(self):
        both = self.score(odds=[0.5, 0.55])
        one = self.score(odds=[0.5, 0.97])
        self.assertGreater(both["score"], one["score"])
        self.assertTrue(any("playoff race" in r for r in both["reasons"]))
        self.assertFalse(any("playoff race" in r for r in one["reasons"]))
        self.assertEqual(self.score(odds=[None, 0.5])["score"], self.score()["score"])

    def test_a_star_counts_only_at_the_threshold(self):
        star = {"name": "A Star", "ppg": 1.5, "gp": 20}
        self.assertTrue(any("A Star" in r for r in self.score(star=star)["reasons"]))
        self.assertGreater(self.score(star=star)["score"], self.score()["score"])
        self.assertEqual(self.score(star={"name": "B", "ppg": 0.9, "gp": 20})["score"], self.score()["score"])

    def test_your_players_count_up_to_a_cap_and_a_followed_team_adds_more(self):
        one = self.score(yours=["A"])
        five = self.score(yours=["A", "B", "C", "D", "E"])
        self.assertEqual(five["score"] - self.score()["score"], tn.W_PLAYER * tn.MAX_PLAYERS)
        self.assertGreater(five["score"], one["score"])
        self.assertIn("and 2 more", five["reasons"][0])
        team = self.score(teams_followed=["EDM"])
        self.assertEqual(team["score"] - self.score()["score"], tn.W_TEAM)

    def test_no_information_still_scores(self):
        out = tn.score_game(None, None, None, None, None, [], [])
        self.assertEqual(out, {"score": 0.0, "reasons": []})

    def test_reasons_come_most_valuable_first(self):
        out = self.score(win=0.5, yours=["A", "B"], odds=[0.5, 0.5])
        self.assertTrue(out["reasons"][0].startswith("Your players"))


if __name__ == "__main__":
    unittest.main()
