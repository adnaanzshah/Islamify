"""[Block (1) Start : 3D/2.5D Interactive Physics Vector Renderer]"""

import math
import random
from typing import List, Tuple

from PIL import ImageDraw


class PhysicsNode3D:
    """A 3D particle/vector node that orbits, bounces, and interacts with sprites and other nodes."""

    def __init__(self, width: int, height: int, seed_idx: int) -> None:
        self.width = width
        self.height = height
        rng = random.Random(1000 + seed_idx)
        self.x = rng.uniform(-width * 0.65, width * 0.65)
        self.y = rng.uniform(-height * 0.55, height * 0.55)
        self.z = rng.uniform(180.0, 950.0)
        self.vx = rng.uniform(-2.6, 2.6)
        self.vy = rng.uniform(-2.2, 2.2)
        self.vz = rng.uniform(-3.0, 3.0)
        self.base_radius = rng.uniform(5.0, 13.0)
        self.color = rng.choice(
            [
                (56, 189, 248),  # Cyan
                (139, 92, 246),  # Violet
                (52, 211, 153),  # Emerald
                (250, 204, 21),  # Amber
                (244, 114, 182),  # Rose
            ]
        )

    def step(self, target_x: float, target_y: float, beat_energy: float) -> None:
        """Updates 3D position with gravity/attraction toward the active sprite and boundary bounce."""
        # Subtle orbital attraction toward the active sprite center (relative coords)
        dx = target_x - self.x
        dy = target_y - self.y
        dist = math.sqrt(dx * dx + dy * dy) + 1e-4

        # Keep a dynamic ring around the sprite instead of collapsing into a single dot
        desired_dist = 310.0 + 90.0 * beat_energy
        force = (dist - desired_dist) * 0.00018
        self.vx += (dx / dist) * force
        self.vy += (dy / dist) * force

        # Damping so velocity stays smooth and fluid
        self.vx *= 0.992
        self.vy *= 0.992
        self.vz *= 0.995

        self.x += self.vx
        self.y += self.vy
        self.z += self.vz

        # Soft 3D bounds
        lim_x, lim_y = self.width * 0.72, self.height * 0.62
        if abs(self.x) > lim_x:
            self.vx *= -0.95
            self.x = max(-lim_x, min(lim_x, self.x))
        if abs(self.y) > lim_y:
            self.vy *= -0.95
            self.y = max(-lim_y, min(lim_y, self.y))
        if self.z < 160.0 or self.z > 980.0:
            self.vz *= -0.95
            self.z = max(160.0, min(980.0, self.z))

    def project(self, fov: float = 520.0) -> Tuple[float, float, float, float]:
        """Projects 3D (x, y, z) to 2D screen (sx, sy, scale, depth_z)."""
        scale = fov / max(120.0, self.z)
        sx = self.width * 0.5 + self.x * scale
        sy = self.height * 0.44 + self.y * scale
        return sx, sy, scale, self.z


class PhysicsField25D:
    """Renders interactive 3D-projected vectors, shockwaves, and perspective grid behind/around sprites."""

    def __init__(
        self, width: int = 1080, height: int = 1920, num_nodes: int = 34
    ) -> None:
        self.width = width
        self.height = height
        self.nodes: List[PhysicsNode3D] = [
            PhysicsNode3D(width, height, i) for i in range(num_nodes)
        ]
        self.pulse_radius = 0.0
        self.pulse_active = False

    def trigger_beat_pulse(self) -> None:
        """Triggers an expanding 3D shockwave ring & slight impulse when a new beat/sprite enters."""
        self.pulse_radius = 60.0
        self.pulse_active = True
        for n in self.nodes:
            n.vx *= 1.18
            n.vy *= 1.18

    def draw_frame(
        self,
        draw: ImageDraw.ImageDraw,
        sprite_center_x: float,
        sprite_center_y: float,
        global_t: float,
        beat_t: float,
    ) -> None:
        """Updates physics simulation and draws perspective floor grid, vectors, shockwave, and 3D nodes."""
        # 1. Perspective 3D grid floor receding toward the horizon
        horizon_y = int(self.height * 0.62)
        grid_color = (40, 62, 102)
        for i in range(-6, 7):
            bx = self.width * 0.5 + i * 240
            tx = self.width * 0.5 + i * 48
            draw.line([(tx, horizon_y), (bx, self.height)], fill=grid_color, width=2)
        for r in range(8):
            frac = ((r / 8.0) + (global_t * 0.25)) % 1.0
            y = int(horizon_y + (self.height - horizon_y) * (frac * frac))
            draw.line([(0, y), (self.width, y)], fill=grid_color, width=2)

        # 2. Step physics nodes toward the moving sprite center
        rel_tx = sprite_center_x - self.width * 0.5
        rel_ty = sprite_center_y - self.height * 0.44
        beat_energy = max(0.0, 1.0 - beat_t * 2.2)

        projected = []
        for node in self.nodes:
            node.step(rel_tx, rel_ty, beat_energy)
            projected.append((node, *node.project()))

        # Sort back-to-front by Z depth for proper 3D overlap
        projected.sort(key=lambda item: item[4], reverse=True)

        # 3. Draw shockwave ring on beat transition
        if self.pulse_active:
            self.pulse_radius += 26.0
            pr = self.pulse_radius
            if pr > 980.0:
                self.pulse_active = False
            else:
                fade = max(0, int(190 * (1.0 - pr / 980.0)))
                ring_color = (56, min(255, 189 + fade // 4), 248)
                draw.ellipse(
                    (
                        sprite_center_x - pr,
                        sprite_center_y - pr * 0.55,
                        sprite_center_x + pr,
                        sprite_center_y + pr * 0.55,
                    ),
                    outline=ring_color,
                    width=4,
                )

        # 4. Draw vector interaction lines between nearby nodes & toward the sprite card
        link_dist = 240.0
        for i in range(len(projected)):
            n1, x1, y1, s1, _ = projected[i]
            # Tether close nodes softly to the sprite center
            d_sprite = math.hypot(x1 - sprite_center_x, y1 - sprite_center_y)
            if d_sprite < 460.0:
                draw.line(
                    [(x1, y1), (sprite_center_x, sprite_center_y)],
                    fill=(38, 72, 118),
                    width=2,
                )
            for j in range(i + 1, len(projected)):
                _, x2, y2, _, _ = projected[j]
                if math.hypot(x2 - x1, y2 - y1) < link_dist:
                    draw.line([(x1, y1), (x2, y2)], fill=(56, 118, 178), width=2)

        # 5. Draw 3D-scaled glowing nodes
        for node, sx, sy, sc, _ in projected:
            r = max(2.5, node.base_radius * sc)
            draw.ellipse((sx - r, sy - r, sx + r, sy + r), fill=node.color)
            core = r * 0.45
            draw.ellipse(
                (sx - core, sy - core, sx + core, sy + core), fill=(248, 250, 252)
            )


""" [Block (1) End : 3D/2.5D Interactive Physics Vector Renderer]"""
