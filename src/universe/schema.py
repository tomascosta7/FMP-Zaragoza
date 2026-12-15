"""Zaragoza Tracking Universe — canonical schema (zaragoza-universe-v1).

Modelled on the NBA Tracking Universe student package (nba-tracking-universe-v1), adapted to
women's FIBA basketball and to tracking built from broadcast video:
- court in metres (FIBA 28 x 15 m), x along the length (0-28), y across the width (0-15);
- every row keeps provenance and confidence; derived values are never presented as official;
- extra tables for video sources, video anchors, camera calibration and manual labels.
Each column: (name, dtype, description, unit, key_role).
"""
SCHEMA_VERSION = "zaragoza-universe-v1"
SEASON = "2026-27"
COURT_L, COURT_W = 28.0, 15.0

COMMON = [
    ("schema_version", "string", "Schema version.", "", ""),
    ("season", "string", "Season.", "", ""),
    ("game_id", "string", "Stable game identifier and partition key (source prefix + source id).", "", "identifier/join key"),
]


def _xy(prefix=""):
    return [
        (f"{prefix}x", "float64", "Canonical court X (along the length, 0-28).", "metres", ""),
        (f"{prefix}y", "float64", "Canonical court Y (across the width, 0-15).", "metres", ""),
    ]


EVENT_COLS = COMMON + [
    ("event_id", "string", "Event id (game_id + play number).", "", "identifier/join key"),
    ("play_number", "int64", "Source play number.", "", ""),
    ("period", "int64", "Period number (5+ = overtime).", "", ""),
    ("game_clock", "string", "Game clock as logged (MM:SS remaining).", "", ""),
    ("clock_s", "float64", "Remaining seconds in the period.", "seconds", ""),
    ("elapsed_s", "float64", "Elapsed game seconds since tip-off.", "seconds", "identifier/join key"),
    ("log_time_utc", "string", "Wall-clock time the scorer logged the action (UTC).", "", ""),
    ("timestamp_ms", "int64", "Unix ms of log_time_utc (scorer log time, not the exact action time).", "milliseconds", ""),
    ("video_time_ms", "float64", "Position of the action in the source video (from video sync); null until synced.", "milliseconds", ""),
    ("event_type", "string", "Normalised official event family.", "", ""),
    ("subtype", "string", "Subtype.", "", ""),
    ("description", "string", "Source description.", "", ""),
    ("team_id", "Int64", "Source team id.", "", "identifier/join key"),
    ("team", "string", "Team name.", "", ""),
    ("player_id", "float64", "Stable source player id.", "", "identifier/join key"),
    ("assist_player_id", "float64", "Assisting player (made shots).", "", ""),
    ("block_player_id", "float64", "Blocking player (missed shots).", "", ""),
    ("steal_player_id", "float64", "Player who stole the ball (turnovers).", "", ""),
    ("made", "boolean", "Shot outcome when applicable.", "", ""),
    ("score_home", "Int64", "Home score after the action.", "", ""),
    ("score_away", "Int64", "Away score after the action.", "", ""),
] + _xy() + [
    ("coordinate_source", "string", "Origin of x/y (feb_shotchart, tracking, none).", "", ""),
    ("spatial_valid", "boolean", "True when x/y fall inside the 28 x 15 m court.", "", ""),
    ("provenance", "string", "Origin of the row.", "", ""),
    ("confidence", "string", "official / derived / inferred.", "", ""),
]

TABLES = {
    # ---------------- official layer ----------------
    "official_events": EVENT_COLS,
    "shots": EVENT_COLS + [
        ("shot_value", "Int64", "2 or 3 (free throws are not in this table).", "points", ""),
        ("dist_m", "float64", "Distance to the attacked rim.", "metres", ""),
        ("zone", "string", "Shot zone (Restricted area, Paint (non-RA), Mid-range, Corner 3, Above-break 3).", "", ""),
    ],
    "rebounds": EVENT_COLS + [("rebound_kind", "string", "offensive / defensive / unknown (from the previous miss).", "", "")],
    "turnovers": EVENT_COLS,
    "fouls": EVENT_COLS,
    "possessions": COMMON + [
        ("possession_id", "string", "Possession id.", "", "identifier/join key"),
        ("period", "Int64", "Period.", "", ""),
        ("team_id", "Int64", "Offensive team id.", "", ""),
        ("team", "string", "Offensive team.", "", ""),
        ("start_elapsed_s", "float64", "Start (elapsed game seconds).", "seconds", ""),
        ("end_elapsed_s", "float64", "End (elapsed game seconds).", "seconds", ""),
        ("start_type", "string", "How the possession started.", "", ""),
        ("outcome", "string", "How the possession ended.", "", ""),
        ("points", "Int64", "Points scored.", "points", ""),
        ("off_lineup", "string", "Offensive lineup (player ids).", "", ""),
        ("def_lineup", "string", "Defensive lineup (player ids).", "", ""),
        ("first_att_s", "float64", "Seconds to the first attempt.", "seconds", ""),
        ("after_timeout", "boolean", "Possession right after a timeout.", "", ""),
        ("start_video_ms", "float64", "Start in the video (after sync).", "milliseconds", ""),
        ("end_video_ms", "float64", "End in the video (after sync).", "milliseconds", ""),
        ("tracking_available", "boolean", "Whether tracking frames exist for the possession.", "", ""),
        ("provenance", "string", "Origin of the row.", "", ""),
        ("confidence", "string", "Confidence label.", "", ""),
    ],
    "lineups": COMMON + [
        ("lineup_id", "string", "Lineup interval id.", "", "identifier/join key"),
        ("period", "Int64", "Period.", "", ""),
        ("start_elapsed_s", "float64", "Start of the interval.", "seconds", ""),
        ("end_elapsed_s", "float64", "End of the interval.", "seconds", ""),
        ("home_players_json", "string", "Home players on court (ids).", "", ""),
        ("away_players_json", "string", "Away players on court (ids).", "", ""),
        ("provenance", "string", "Origin of the row.", "", ""),
    ],
    # ---------------- tracking layer (filled by the tracker) ----------------
    "tracking_frames": COMMON + [
        ("frame_index", "Int64", "Sequential frame number within the game (canonical 5 Hz).", "", "identifier/join key"),
        ("video_time_ms", "float64", "Position in the source video.", "milliseconds", "identifier/join key"),
        ("period", "Int64", "Period.", "", ""),
        ("elapsed_s", "float64", "Elapsed game seconds.", "seconds", ""),
        ("clock_s", "float64", "Remaining seconds in the period.", "seconds", ""),
        ("camera_view", "string", "main / replay / closeup / graphics.", "", ""),
        ("homography_id", "string", "Calibration used for this frame.", "", ""),
    ] + _xy("ball_") + [
        ("ball_owner_id", "float64", "Ball handler when known.", "", ""),
        ("observed_players", "Int64", "Players with a position in this frame.", "", ""),
        ("all_ten_and_ball_observed", "boolean", "All 10 players and the ball observed.", "", ""),
        ("lineup_known", "boolean", "Lineup known from the official layer.", "", ""),
    ],
    "player_tracking": COMMON + [
        ("frame_index", "Int64", "Frame number.", "", "identifier/join key"),
        ("video_time_ms", "float64", "Position in the source video.", "milliseconds", ""),
        ("player_id", "float64", "Stable source player id (null while unidentified).", "", "identifier/join key"),
        ("track_id", "Int64", "Tracker id before identification.", "", ""),
        ("team_id", "Int64", "Team id.", "", ""),
    ] + _xy() + [
        ("speed_ms", "float64", "Smoothed speed.", "m/s", ""),
        ("detection_confidence", "float64", "Detector confidence 0-1.", "", ""),
        ("id_method", "string", "jersey_ocr / manual / propagated.", "", ""),
        ("interpolated", "boolean", "Position interpolated, not observed.", "", ""),
        ("spatial_valid", "boolean", "Inside the court.", "", ""),
        ("provenance", "string", "Origin of the row.", "", ""),
    ],
    "ball_tracking": COMMON + [
        ("frame_index", "Int64", "Frame number.", "", "identifier/join key"),
        ("video_time_ms", "float64", "Position in the source video.", "milliseconds", ""),
    ] + _xy() + [
        ("detection_confidence", "float64", "Detector confidence 0-1.", "", ""),
        ("interpolated", "boolean", "Position interpolated.", "", ""),
        ("spatial_valid", "boolean", "Inside the court.", "", ""),
        ("provenance", "string", "Origin of the row.", "", ""),
    ],
    "passes": COMMON + [
        ("pass_id", "string", "Pass id.", "", "identifier/join key"),
        ("release_video_ms", "float64", "Release time in the video.", "milliseconds", ""),
        ("catch_video_ms", "float64", "Catch time in the video.", "milliseconds", ""),
        ("passer_id", "float64", "Passer.", "", ""),
        ("receiver_id", "float64", "Receiver.", "", ""),
        ("team_id", "Int64", "Team.", "", ""),
        ("kind", "string", "Pass kind.", "", ""),
    ] + _xy() + _xy("end_") + [
        ("distance_m", "float64", "Pass length.", "metres", ""),
        ("spatial_valid", "boolean", "Inside the court.", "", ""),
        ("provenance", "string", "Origin of the row.", "", ""),
        ("confidence", "string", "Confidence label.", "", ""),
    ],
    "derived_events": COMMON + [
        ("derived_event_id", "string", "Derived event id.", "", "identifier/join key"),
        ("action_type", "string", "on_ball / help / closeout / off_ball / drives / cuts / sets / shots.", "", ""),
        ("start_video_ms", "float64", "Start in the video.", "milliseconds", ""),
        ("end_video_ms", "float64", "End in the video.", "milliseconds", ""),
        ("elapsed_s", "float64", "Elapsed game seconds at start.", "seconds", ""),
        ("actor_id", "float64", "Main player.", "", ""),
    ] + _xy() + [
        ("attributes_json", "string", "Action-specific fields (same keys as the NBA package where possible).", "", ""),
        ("spatial_valid", "boolean", "Inside the court.", "", ""),
        ("provenance", "string", "Detector name and version (e.g. zgz_detector_v1).", "", ""),
        ("confidence", "string", "Confidence label or score.", "", ""),
    ],
    "quality_intervals": COMMON + [
        ("interval_id", "string", "Interval id.", "", "identifier/join key"),
        ("period", "Int64", "Period.", "", ""),
        ("start_elapsed_s", "float64", "Start.", "seconds", ""),
        ("end_elapsed_s", "float64", "End.", "seconds", ""),
        ("start_video_ms", "float64", "Start in the video.", "milliseconds", ""),
        ("end_video_ms", "float64", "End in the video.", "milliseconds", ""),
        ("has_tracking", "boolean", "Tracking exists for the interval.", "", ""),
        ("reason", "string", "not_yet_tracked / replay / occlusion / camera_cut / graphics / ok.", "", ""),
    ],
    # ---------------- video and ground truth (new vs the NBA package) ----------------
    "video_sources": COMMON + [
        ("video_id", "string", "Video id.", "", "identifier/join key"),
        ("source", "string", "Broadcaster / platform.", "", ""),
        ("local_path", "string", "Where the file lives on this computer (never copied, never in git).", "", ""),
        ("duration_s", "float64", "Duration.", "seconds", ""),
        ("fps", "float64", "Frames per second.", "", ""),
        ("width", "Int64", "Width.", "pixels", ""),
        ("height", "Int64", "Height.", "pixels", ""),
        ("rights_note", "string", "Terms / rights note.", "", ""),
    ],
    "video_anchors": COMMON + [
        ("anchor_id", "string", "Anchor id.", "", "identifier/join key"),
        ("video_id", "string", "Video id.", "", ""),
        ("period", "Int64", "Period.", "", ""),
        ("clock_s", "float64", "Game clock at the anchor (remaining seconds).", "seconds", ""),
        ("elapsed_s", "float64", "Elapsed game seconds at the anchor.", "seconds", ""),
        ("video_time_ms", "float64", "Video position of the anchor.", "milliseconds", ""),
        ("method", "string", "manual / scoreboard_ocr / pbp_logtime.", "", ""),
        ("note", "string", "Note.", "", ""),
    ],
    "camera_calibration": COMMON + [
        ("homography_id", "string", "Homography id.", "", "identifier/join key"),
        ("video_id", "string", "Video id.", "", ""),
        ("start_video_ms", "float64", "Valid from.", "milliseconds", ""),
        ("end_video_ms", "float64", "Valid until.", "milliseconds", ""),
        ("h_json", "string", "3x3 image-to-court homography (metres).", "", ""),
        ("reprojection_error_m", "float64", "Mean reprojection error of the court keypoints.", "metres", ""),
        ("method", "string", "manual_keypoints / auto.", "", ""),
    ],
    "manual_labels": COMMON + [
        ("label_id", "string", "Label id.", "", "identifier/join key"),
        ("label_type", "string", "pnr_coverage / closeout / help / screen / ...", "", ""),
        ("start_video_ms", "float64", "Start in the video.", "milliseconds", ""),
        ("end_video_ms", "float64", "End in the video.", "milliseconds", ""),
        ("elapsed_s", "float64", "Elapsed game seconds.", "seconds", ""),
        ("players_json", "string", "Players involved (ids and roles).", "", ""),
        ("value", "string", "Label value (e.g. drop, switch, hedge, ice, trap).", "", ""),
        ("labeller", "string", "Who labelled it.", "", ""),
        ("note", "string", "Note.", "", ""),
    ],
}

CATALOG = {
    "games": [
        ("season", "string", "Season.", "", ""),
        ("game_id", "string", "Game id.", "", "identifier/join key"),
        ("source_game_id", "Int64", "Id in the source (FEB / FIBA).", "", ""),
        ("competition", "string", "Competition.", "", ""),
        ("round", "string", "Round.", "", ""),
        ("date", "string", "Local date.", "", ""),
        ("venue", "string", "Venue.", "", ""),
        ("home_team_id", "Int64", "Home team id.", "", ""),
        ("home_team", "string", "Home team.", "", ""),
        ("away_team_id", "Int64", "Away team id.", "", ""),
        ("away_team", "string", "Away team.", "", ""),
        ("home_score", "Int64", "Home score.", "", ""),
        ("away_score", "Int64", "Away score.", "", ""),
        ("official_events", "Int64", "Official events.", "", ""),
        ("possessions", "Int64", "Possessions.", "", ""),
        ("has_video", "boolean", "A video source is registered.", "", ""),
        ("video_synced", "boolean", "Video anchors exist for all periods.", "", ""),
        ("tracking_frames", "Int64", "Tracking frames (0 until tracked).", "", ""),
        ("status", "string", "official_only / synced / tracked.", "", ""),
        ("built_at_utc", "string", "Build time.", "", ""),
    ],
    "teams": [
        ("season", "string", "Season.", "", ""),
        ("team_id", "Int64", "Team id.", "", "identifier/join key"),
        ("name", "string", "Name.", "", ""),
        ("source", "string", "feb / fiba.", "", ""),
    ],
    "players": [
        ("season", "string", "Season.", "", ""),
        ("player_id", "Int64", "Player id.", "", "identifier/join key"),
        ("player_name", "string", "Name.", "", ""),
        ("team_id", "Int64", "Team id.", "", ""),
        ("jersey", "string", "Jersey.", "", ""),
        ("height_cm", "float64", "Height (to fill).", "cm", ""),
        ("weight_kg", "float64", "Weight (to fill).", "kg", ""),
        ("position", "string", "Position (to fill).", "", ""),
        ("nationality", "string", "Nationality (to fill).", "", ""),
        ("photo_url", "string", "Photo URL.", "", ""),
        ("source", "string", "feb / fiba.", "", ""),
    ],
    "rosters": [
        ("season", "string", "Season.", "", ""),
        ("game_id", "string", "Game id.", "", "identifier/join key"),
        ("player_id", "Int64", "Player id.", "", "identifier/join key"),
        ("team_id", "Int64", "Team id.", "", ""),
        ("jersey", "string", "Jersey.", "", ""),
        ("starter", "boolean", "Started the game.", "", ""),
        ("minutes", "float64", "Minutes played.", "minutes", ""),
    ],
}


def conform(df, cols):
    """Return df with exactly the schema columns, in order, with schema dtypes."""
    import pandas as pd
    out = pd.DataFrame(index=df.index)
    for name, dtype, *_ in cols:
        s = df[name] if name in df.columns else pd.Series([None] * len(df), index=df.index)
        if dtype == "string":
            s = s.astype("string")
        elif dtype == "boolean":
            s = s.astype("boolean")
        elif dtype == "Int64":
            s = pd.to_numeric(s, errors="coerce").round().astype("Int64")
        else:
            s = pd.to_numeric(s, errors="coerce").astype(dtype)
        out[name] = s
    return out.reset_index(drop=True)
