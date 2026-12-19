"""[Block (1) Start : Pseudo-2.5D Dynamic Sprite Motion Filters]"""


def build_25d_zoompan_filter(
    duration_sec: float = 3.0,
    fps: int = 30,
    width: int = 1080,
    height: int = 1920,
    direction: str = "in",
) -> str:
    """Returns an FFmpeg filter producing smooth Ken Burns / 2.5D depth drift."""
    frames = max(1, int(duration_sec * fps))
    if direction == "out":
        z_expr = "if(lte(zoom,1.0),1.15,max(1.0,zoom-0.0018))"
    elif direction == "pan_right":
        z_expr = "1.12"
    else:
        z_expr = "min(zoom+0.0018,1.18)"

    x_expr = (
        "iw/2-(iw/zoom/2)" if direction != "pan_right" else f"(iw-iw/zoom)*on/{frames}"
    )
    y_expr = "ih/2-(ih/zoom/2)"
    return (
        f"scale={width * 2}:{height * 2}:force_original_aspect_ratio=increase,"
        f"crop={width * 2}:{height * 2},"
        f"zoompan=z='{z_expr}':x='{x_expr}':y='{y_expr}':d={frames}:s={width}x{height}:fps={fps},"
        f"format=yuv420p"
    )


""" [Block (1) End : Pseudo-2.5D Dynamic Sprite Motion Filters]"""
