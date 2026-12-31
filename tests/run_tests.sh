#!/bin/bash
# Run every test, each with a clean set of temporary state files. Prints only failures, then "finished".
# Usage: bash tests/run_tests.sh   (from anywhere)
cd "$(dirname "$0")"
export OWNER_ID=1535614224850624554
for t in test_*.py; do
  rm -f /tmp/pt_*.json /tmp/pt_h.jsonl
  export BLOCKLIST_FILE=/tmp/pt_b.json ROLES_FILE=/tmp/pt_r.json HISTORY_FILE=/tmp/pt_h.jsonl RATINGS_FILE=/tmp/pt_ra.json PREFIXES_FILE=/tmp/pt_p.json FLAGS_FILE=/tmp/pt_f.json MINES_FILE=/tmp/pt_m.json MINES_SETTINGS_FILE=/tmp/pt_ms.json CHESS_FILE=/tmp/pt_c.json CHESS_STATS_FILE=/tmp/pt_cs.json CHESS_SETTINGS_FILE=/tmp/pt_cset.json WINEMOJI_FILE=/tmp/pt_w.json WINEMOJI_LIBRARY_FILE=/tmp/pt_wl.json COSMETICS_FILE=/tmp/pt_co.json FOURROW_FILE=/tmp/pt_fg.json FOURROW_STATS_FILE=/tmp/pt_fs.json RESTART_FILE=/tmp/pt_rs.json WHATSNEW_FILE=/tmp/pt_wn.json ERRORS_FILE=/tmp/pt_err.json GAMELOG_FILE=/tmp/pt_gl.json PERIODSTATS_FILE=/tmp/pt_ps.json PUZZLE_FILE=/tmp/pt_pz.json CUSTOMROLES_FILE=/tmp/pt_cr.json ROLETAGS_FILE=/tmp/pt_rt.json MAFIA_STATS_FILE=/tmp/pt_maf.json MAFIA_ROOMS_FILE=/tmp/pt_mafr.json PANEL_FILE=/tmp/pt_panel.json PRICES_FILE=/tmp/pt_prices.json PROFILES_FILE=/tmp/pt_prof.json COINS_FILE=/tmp/pt_coins.json PROFILE_DIR=/tmp/pt_prof_pics TICTACTOE_FILE=/tmp/pt_tg.json TICTACTOE_STATS_FILE=/tmp/pt_ts.json BATTLESHIP_FILE=/tmp/pt_bg.json BATTLESHIP_STATS_FILE=/tmp/pt_bst.json ACTIVE_FILE=/tmp/pt_ag.json
  out=$(timeout 600 python3 -I "$t" 2>&1)
  if echo "$out" | grep -qE "Traceback|AssertionError|fail= *[1-9]|^FAIL|^[1-9][0-9]* failures"; then echo "== $t"; echo "$out" | grep -E "Traceback|Error|FAIL|fail=|failures" | head -8; fi
done
echo finished
