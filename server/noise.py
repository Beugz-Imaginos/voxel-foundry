"""Pure-Python OpenSimplex 2D/3D noise implementation.
No external dependencies required.
"""

import random
import math

# Gradients for 2D simplex noise
_GRADIENTS_2D = [
    (1, 1), (-1, 1), (1, -1), (-1, -1),
    (1, 0), (-1, 0), (0, 1), (0, -1),
    (1, 1), (-1, 1), (1, -1), (-1, -1),
]

# Gradients for 3D simplex noise (12 edges of a cube)
_GRADIENTS_3D = [
    (1, 1, 0), (-1, 1, 0), (1, -1, 0), (-1, -1, 0),
    (1, 0, 1), (-1, 0, 1), (1, 0, -1), (-1, 0, -1),
    (0, 1, 1), (0, -1, 1), (0, 1, -1), (0, -1, -1),
]

# Skew/unskew constants for 2D simplex
_F2 = 0.5 * (math.sqrt(3.0) - 1.0)
_G2 = (3.0 - math.sqrt(3.0)) / 6.0

# Skew/unskew constants for 3D simplex
_F3 = 1.0 / 3.0
_G3 = 1.0 / 6.0


class OpenSimplex:
    """OpenSimplex 2D/3D noise generator."""

    def __init__(self, seed=0):
        self._perm = list(range(256))
        rng = random.Random(seed)
        rng.shuffle(self._perm)
        # Duplicate for overflow handling
        self._perm = self._perm + self._perm

    def noise2(self, x, y):
        """Compute 2D simplex noise at (x, y). Returns value in [-1, 1]."""
        # Skew input space to determine simplex cell
        s = (x + y) * _F2
        i = math.floor(x + s)
        j = math.floor(y + s)

        # Unskew back to (x, y) space
        t = (i + j) * _G2
        x0 = x - (i - t)
        y0 = y - (j - t)

        # Determine which simplex triangle we're in
        if x0 > y0:
            i1, j1 = 1, 0  # Lower triangle
        else:
            i1, j1 = 0, 1  # Upper triangle

        x1 = x0 - i1 + _G2
        y1 = y0 - j1 + _G2
        x2 = x0 - 1.0 + 2.0 * _G2
        y2 = y0 - 1.0 + 2.0 * _G2

        # Hash coordinates of the three simplex corners
        ii = i & 255
        jj = j & 255

        # Calculate contributions from the three corners
        n0 = self._contribution(ii, jj, x0, y0)
        n1 = self._contribution(ii + i1, jj + j1, x1, y1)
        n2 = self._contribution(ii + 1, jj + 1, x2, y2)

        # Scale to [-1, 1]
        return 70.0 * (n0 + n1 + n2)

    def _contribution(self, ii, jj, x, y):
        """Calculate the contribution from one simplex corner."""
        t = 0.5 - x * x - y * y
        if t < 0:
            return 0.0
        t *= t
        gi = self._perm[ii + self._perm[jj & 255]] % len(_GRADIENTS_2D)
        gx, gy = _GRADIENTS_2D[gi]
        return t * t * (gx * x + gy * y)

    def noise3(self, x, y, z):
        """Compute 3D simplex noise at (x, y, z). Returns value in [-1, 1]."""
        # Skew the input space to determine which simplex cell we're in
        s = (x + y + z) * _F3
        i = math.floor(x + s)
        j = math.floor(y + s)
        k = math.floor(z + s)

        # Unskew the cell origin back to (x, y, z) space
        t = (i + j + k) * _G3
        x0 = x - (i - t)
        y0 = y - (j - t)
        z0 = z - (k - t)

        # Determine which simplex we are in (6 possible tetrahedra)
        if x0 >= y0:
            if y0 >= z0:
                i1, j1, k1 = 1, 0, 0
                i2, j2, k2 = 1, 1, 0
            elif x0 >= z0:
                i1, j1, k1 = 1, 0, 0
                i2, j2, k2 = 1, 0, 1
            else:
                i1, j1, k1 = 0, 0, 1
                i2, j2, k2 = 1, 0, 1
        else:
            if y0 < z0:
                i1, j1, k1 = 0, 0, 1
                i2, j2, k2 = 0, 1, 1
            elif x0 < z0:
                i1, j1, k1 = 0, 1, 0
                i2, j2, k2 = 0, 1, 1
            else:
                i1, j1, k1 = 0, 1, 0
                i2, j2, k2 = 1, 1, 0

        # Offsets for the four corners in (x, y, z) coords
        x1 = x0 - i1 + _G3
        y1 = y0 - j1 + _G3
        z1 = z0 - k1 + _G3

        x2 = x0 - i2 + 2.0 * _G3
        y2 = y0 - j2 + 2.0 * _G3
        z2 = z0 - k2 + 2.0 * _G3

        x3 = x0 - 1.0 + 3.0 * _G3
        y3 = y0 - 1.0 + 3.0 * _G3
        z3 = z0 - 1.0 + 3.0 * _G3

        # Hash coordinates of the four simplex corners
        ii = i & 255
        jj = j & 255
        kk = k & 255

        # Calculate contributions from the four corners
        n0 = self._contribution3(ii, jj, kk, x0, y0, z0)
        n1 = self._contribution3(ii + i1, jj + j1, kk + k1, x1, y1, z1)
        n2 = self._contribution3(ii + i2, jj + j2, kk + k2, x2, y2, z2)
        n3 = self._contribution3(ii + 1, jj + 1, kk + 1, x3, y3, z3)

        # Scale to [-1, 1]
        return 32.0 * (n0 + n1 + n2 + n3)

    def _contribution3(self, ii, jj, kk, x, y, z):
        """Calculate the contribution from one 3D simplex corner."""
        t = 0.6 - x * x - y * y - z * z
        if t < 0:
            return 0.0
        t *= t
        gi = self._perm[ii + self._perm[(jj + self._perm[kk & 255]) & 255]] % len(_GRADIENTS_3D)
        gx, gy, gz = _GRADIENTS_3D[gi]
        return t * t * (gx * x + gy * y + gz * z)
