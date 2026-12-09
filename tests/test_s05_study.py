"""Independent numerical checks for the bounded study kernels."""

import ctypes as ct
from itertools import product
from math import exp, factorial, fsum, log
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from scripts.s05_probability import PoissonPair, poisson_support


class StudyKernelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        path = Path(directory.name) / "study.so"
        subprocess.run([
            "/usr/bin/g++", "-B/usr/bin/", "-std=c++17", "-O3", "-Wall", "-Wextra", "-Werror",
            "-shared", "-fPIC", "tools/s05_study_kernels.cpp", "-o", str(path),
        ], check=True)
        dll = ct.CDLL(str(path))
        ds = ct.POINTER(ct.c_double)
        dll.s05_marginal.argtypes = [ct.c_int, ds, ds, ct.c_int, ds, ds]
        dll.s05_marginal.restype = None
        dll.s05_predict.argtypes = [ds, ds, ct.c_int, ct.c_ulonglong, ct.c_int, ds,
                                    ct.POINTER(ct.c_int)]
        dll.s05_predict.restype = ct.c_int
        cls.dll = dll

    def test_quadrature_normalizer_gradient_and_hessian(self):
        # Independent discrete quadrature with normalized weights and a direct
        # diagonal Poisson sum. This checks centering constants too.
        nodes = ((-.12, .03, .18), (0, 0, .41), (.06, -.15, .41))
        checked_nodes = (ct.c_double * 9)(*(v for h, a, w in nodes for v in (h, a, log(w))))
        obs = (31, 26)
        checked_scores = (ct.c_double * 2)(*obs)

        def evaluate(x, y):
            out = (ct.c_double * 6)()
            self.dll.s05_marginal(1, (ct.c_double * 2)(x, y), checked_scores, 3,
                                  checked_nodes, out)
            return list(out)

        def mass(y, rate):
            return exp(-rate + y*log(rate) - log(factorial(y)))

        x, y = log(32), log(27)
        likelihoods = []
        for dh, da, weight in nodes:
            home, away = exp(x + dh), exp(y + da)
            tie = fsum(mass(i, home)*mass(i, away) for i in range(130))
            likelihoods.append(weight*mass(obs[0], home)*mass(obs[1], away)/(1-tie))
        expected = log(fsum(likelihoods) / (mass(obs[0], obs[0])*mass(obs[1], obs[1])))
        result = evaluate(x, y)
        self.assertAlmostEqual(result[0], expected, places=12)
        eps = 1e-5
        deltas = [(evaluate(x+eps, y), evaluate(x-eps, y)),
                  (evaluate(x, y+eps), evaluate(x, y-eps))]
        for (up, down), indices in zip(deltas, ((1, 3, 4), (2, 4, 5))):
            for k, index in enumerate(indices):
                self.assertAlmostEqual((up[k]-down[k])/(2*eps), result[index], places=6)

    def test_predictive_means_moments_and_tails_under_no_tie_conditioning(self):
        home, away = 72.0, 63.0
        inputs = (ct.c_double * 3)(0, log(home), log(away))
        out = (ct.c_double * 14)()
        draws = (ct.c_int * 8)()
        self.assertEqual(self.dll.s05_predict(inputs, (ct.c_double * 6)(), 0, 1, 1, out, draws), 0)
        (win, loss), (hm, am) = PoissonPair(home, away).summarize()
        for observed, expected in zip((out[0], out[1], out[8], out[13]), (hm, am, win, loss)):
            self.assertAlmostEqual(observed, expected, places=10)
        hlo, hp = poisson_support(home)
        alo, ap = poisson_support(away)
        atoms = [(h, a, ph*pa) for (h, ph), (a, pa) in
                 product(enumerate(hp, hlo), enumerate(ap, alo)) if h != a]
        norm = fsum(p for _, _, p in atoms)
        functions = (lambda h, a: h*h, lambda h, a: a*a, lambda h, a: (h-a)**2,
                     lambda h, a: (h+a)**2, lambda h, a: h-a <= -20,
                     lambda h, a: h-a >= 20, lambda h, a: h+a <= 120,
                     lambda h, a: h+a >= 180)
        for index, fn in zip((4, 5, 6, 7, 9, 10, 11, 12), functions):
            expected = fsum(p*fn(h, a) for h, a, p in atoms)/norm
            self.assertLess(abs(out[index] - expected)/max(1, abs(expected)), 1e-10)
        self.assertTrue(all(h != a for h, a in zip(draws[::2], draws[1::2])))
