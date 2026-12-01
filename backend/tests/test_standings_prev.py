import datetime as dt
import unittest

import standings_prev as sp

D1, D2 = dt.date(2026, 11, 29), dt.date(2026, 11, 30)


def team(abbrev, division, points, gp, rw=0, row=0, w=0, gd=0, conference="East"):
    return {"abbrev": abbrev, "conference": conference, "division": division, "points": points, "games_played": gp,
            "reg_wins": rw, "reg_ot_wins": row, "wins": w, "goal_diff": gd}


def game(day, home, away, hs, as_, period="REG"):
    return {"game_date": day, "home": home, "away": away, "home_score": hs, "away_score": as_, "last_period": period}


class TiebreakTest(unittest.TestCase):
    def order(self, *teams):
        return [t["abbrev"] for t in sorted(teams, key=sp.tiebreak)]

    def test_points_then_fewest_games_then_wins_then_goal_difference(self):
        self.assertEqual(self.order(team("A", "X", 20, 12), team("B", "X", 22, 14)), ["B", "A"])             # more points
        self.assertEqual(self.order(team("A", "X", 20, 12), team("B", "X", 20, 11)), ["B", "A"])             # fewer games
        self.assertEqual(self.order(team("A", "X", 20, 12, rw=5), team("B", "X", 20, 12, rw=6)), ["B", "A"])  # regulation wins
        self.assertEqual(self.order(team("A", "X", 20, 12, rw=5, row=7), team("B", "X", 20, 12, rw=5, row=8)), ["B", "A"])
        self.assertEqual(self.order(team("A", "X", 20, 12, 5, 7, 9, gd=3), team("B", "X", 20, 12, 5, 7, 9, gd=4)), ["B", "A"])


class RewindTest(unittest.TestCase):
    def test_takes_the_last_game_day_back_off_each_team(self):
        teams = [team("A", "X", 10, 6, rw=4, row=4, w=5, gd=3), team("B", "X", 7, 6, rw=3, row=3, w=3, gd=-1)]
        # A beat B 3-1 in regulation on the last day; the day before does not count
        games = [game(D2, "A", "B", 3, 1), game(D1, "A", "B", 5, 0)]
        before = sp.rewind(teams, games)
        self.assertEqual(before["A"], {"points": 8, "games_played": 5, "wins": 4, "reg_wins": 3, "reg_ot_wins": 3, "goal_diff": 1})
        self.assertEqual(before["B"], {"points": 7, "games_played": 5, "wins": 3, "reg_wins": 3, "reg_ot_wins": 3, "goal_diff": 1})

    def test_overtime_and_shootout_losses_are_worth_a_point_and_wins_are_not_regulation_wins(self):
        teams = [team("A", "X", 10, 6, rw=4, row=5, w=5, gd=3), team("B", "X", 7, 6, rw=3, row=3, w=3, gd=-1),
                 team("C", "X", 6, 6, rw=2, row=2, w=3, gd=0), team("D", "X", 6, 6, rw=2, row=2, w=3, gd=0)]
        games = [game(D2, "A", "B", 3, 2, "OT"), game(D2, "C", "D", 1, 2, "SO")]
        before = sp.rewind(teams, games)
        self.assertEqual((before["A"]["points"], before["A"]["reg_wins"], before["A"]["reg_ot_wins"], before["A"]["wins"]), (8, 4, 4, 4))
        self.assertEqual(before["B"]["points"], 6)    # the overtime loss earned a point
        self.assertEqual(before["D"]["reg_ot_wins"], 2)  # a shootout win is a win but neither kind of regulation win
        self.assertEqual((before["D"]["wins"], before["D"]["points"]), (2, 4))
        self.assertEqual(before["C"]["points"], 5)

    def test_nothing_to_rewind(self):
        self.assertIsNone(sp.rewind([team("A", "X", 10, 6)], []))
        self.assertIsNone(sp.rewind([{**team("A", "X", 10, 6), "points": None}], [game(D2, "A", "B", 1, 0)]))


class RanksTest(unittest.TestCase):
    def table(self):
        return [team("A1", "Atl", 30, 20), team("A2", "Atl", 28, 20), team("A3", "Atl", 26, 20), team("A4", "Atl", 25, 20),
                team("A5", "Atl", 20, 20), team("M1", "Met", 29, 20), team("M2", "Met", 27, 20), team("M3", "Met", 24, 20),
                team("M4", "Met", 25, 21), team("W1", "Pac", 40, 20, conference="West")]

    def test_division_conference_league_and_wild_card_places(self):
        r = sp.ranks(self.table())
        self.assertEqual((r["A1"]["division"], r["A5"]["division"], r["M4"]["division"], r["M3"]["division"]), (1, 5, 3, 4))  # M4's 25 beats M3's 24
        self.assertEqual((r["W1"]["league"], r["A1"]["league"], r["A5"]["league"]), (1, 2, 10))
        self.assertEqual((r["A1"]["conference"], r["W1"]["conference"]), (1, 1))
        # top three of a division are not wild card teams (0, as in the feed); the rest of the East rank 1..: A4 (25), M3 (24), A5 (20)
        self.assertEqual([r[a]["wildcard"] for a in ("A1", "A2", "A3", "M1", "M2", "M4", "W1")], [0] * 7)
        self.assertEqual([r[a]["wildcard"] for a in ("A4", "M3", "A5")], [1, 2, 3])


class PreviousRanksTest(unittest.TestCase):
    def test_a_team_that_won_last_night_moves_up_and_the_one_it_passed_moves_down(self):
        teams = [team("A", "X", 10, 6, rw=4, row=4, w=5), team("B", "X", 9, 6, rw=3, row=3, w=4)]
        games = [game(D2, "A", "C", 2, 1)]   # A won last night: 8 points in 5 games before, behind B's 9 in 6
        out = {t["abbrev"]: t for t in sp.with_previous_ranks(teams, games)}
        self.assertEqual((out["A"]["division_rank_prev"], out["B"]["division_rank_prev"]), (2, 1))
        self.assertEqual(out["A"]["league_rank_prev"], 2)

    def test_no_games_means_no_previous_ranks(self):
        out = sp.with_previous_ranks([team("A", "X", 10, 6)], [])
        self.assertIsNone(out[0]["division_rank_prev"])
        self.assertIsNone(out[0]["wildcard_rank_prev"])


if __name__ == "__main__":
    unittest.main()
