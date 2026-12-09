# Bounded conditional approximations using only Julia standard libraries.
using DelimitedFiles, Libdl, LinearAlgebra, Random, SparseArrays, Statistics
BLAS.set_num_threads(1)

function gauss_hermite(order, common, side)
    eig = eigen(SymTridiagonal(zeros(order), sqrt.(1:order-1)))
    points, weights = eig.values, eig.vectors[1, :].^2
    return reduce(hcat, ([common*x + side*y, common*x - side*y, log(wx*wy)]
                        for (x, wx) in zip(points, weights) for (y, wy) in zip(points, weights)))
end

function read_model(dir)
    c = vec(readdlm(joinpath(dir, "context.tsv")))
    n, g, drift = Int.(c[1:3])
    @assert drift == 1
    lp0, lr0, venue, beta, sp, sg, se, so, sd, st, slp, slr, ap, ar = c[4:end]
    games = readdlm(joinpath(dir, "games.tsv"))
    h, a = Int.(games[:, 1]) .+ 1, Int.(games[:, 2]) .+ 1
    d = 3*n + 2
    i = collect(1:g)
    pace = sparse([i; i; i], [2*n .+ h; 2*n .+ a; fill(3*n+1, g)],
                  [fill(st/2, 2*g); fill(slp, g)], g, d)
    one_side = sparse([i; i; i], [h; n .+ a; fill(d, g)],
                      [fill(so, g); fill(-sd, g); fill(slr, g)], g, d)
    other_side = sparse([i; i; i], [a; n .+ h; fill(d, g)],
                        [fill(so, g); fill(-sd, g); fill(slr, g)], g, d)
    offsets = games[:, 3] .- lp0 .- ap .+ sp^2/2
    common = games[:, 3] .+ lr0 .+ ar .+ beta .* offsets .-
        ((beta*sp)^2 + sg^2 + se^2)/2
    constraints = Matrix(sparse(1:3*n, repeat(1:3, inner=n), fill(1/sqrt(n), 3*n), d, 3))
    return (; n, d, g, sp, sg, se, so, sd, st, slp, slr, lp0, lr0, ap, ar, pace,
            pace_precision = pace'pace / sp^2 + I, offsets, constraints,
            home = one_side - beta*pace, away = other_side - beta*pace,
            baseline = permutedims(hcat(common .+ venue .* games[:, 6],
                                        common .- venue .* games[:, 6])),
            scores = permutedims(games[:, 4:5]))
end

function marginal(m, kernel, quad, x; derivatives=2)
    pace_residual = m.offsets - m.pace*x
    logs = m.baseline + permutedims(hcat(m.home*x, m.away*x))
    out = Matrix{Float64}(undef, 6, m.g)
    ccall(kernel, Cvoid, (Cint, Ptr{Cdouble}, Ptr{Cdouble}, Cint, Ptr{Cdouble}, Ptr{Cdouble}),
          m.g, logs, m.scores, size(quad, 2), quad, out)
    density = sum(view(out, 1, :)) - (sum(abs2, pace_residual)/m.sp^2 + sum(abs2, x))/2
    derivatives == 0 && return density
    grad = m.home'out[2, :] + m.away'out[3, :] + m.pace'pace_residual/m.sp^2 - x
    derivatives == 1 && return density, grad
    cross = m.home' * spdiagm(out[5, :]) * m.away
    precision = m.pace_precision - m.home' * spdiagm(out[4, :]) * m.home -
        m.away' * spdiagm(out[6, :]) * m.away - cross - cross'
    return density, grad, Symmetric(precision)
end

center(m, x) = x - m.constraints*(m.constraints'x)

function constrained_factor(m, precision)
    factor = cholesky(precision)
    adjust = factor \ m.constraints
    correction = adjust / (m.constraints'adjust)
    return factor, correction
end

function mode_fit(m, kernel, quad)
    x = zeros(m.d)
    for i in 1:30
        value, grad, precision = marginal(m, kernel, quad, x)
        if norm(center(m, grad), Inf) < 1e-6
            factor, correction = constrained_factor(m, precision)
            return x, precision, factor, correction, i
        end
        factor, correction = constrained_factor(m, precision)
        step = factor \ grad
        step -= correction*(m.constraints'step)
        step_size = 1.0
        while marginal(m, kernel, quad, x + step_size*step; derivatives=0) < value
            step_size /= 2
            step_size > 1e-8 || error("Laplace line search stalled")
        end
        x += step_size*step
    end
    error("Laplace mode failed stationarity check")
end

function approx_draws(m, laplace, rng, draws)
    x, _, factor, correction, _ = laplace
    # For the permuted sparse LLᵀ factor, UP is LᵀP.
    raw = factor.UP \ randn(rng, m.d, draws)
    return x .+ raw - correction*(m.constraints'raw)
end

function mean_field(m, kernel, quad, laplace, rng)
    x, precision = laplace[1:2]
    mu = copy(x)
    log_sigma = -log.(diag(precision))/2
    params = vcat(mu, log_sigma)
    first = zeros(2*m.d)
    second = zeros(2*m.d)
    gradients = similar(params)
    mu = view(params, 1:m.d)
    log_sigma = view(params, m.d+1:2*m.d)
    for i in 1:64
        noise = randn(rng, m.d)
        scale = exp.(log_sigma)
        dev = scale .* noise
        _, g1 = marginal(m, kernel, quad, center(m, mu + dev); derivatives=1)
        _, g2 = marginal(m, kernel, quad, center(m, mu - dev); derivatives=1)
        # Three orthogonal gauge directions retain an independent N(0, 1) prior.
        g1 = center(m, g1) - m.constraints*(m.constraints'*(mu + dev))
        g2 = center(m, g2) - m.constraints*(m.constraints'*(mu - dev))
        gradients[1:m.d] = (g1 + g2)/2
        gradients[m.d+1:end] = ((g1 - g2)/2) .* dev .+ 1
        first .= .9 .* first .+ .1 .* gradients
        second .= .99 .* second .+ .01 .* gradients.^2
        params .+= (.035 / sqrt(1 + i/16)) .* (first ./ (1-.9^i)) ./
            (sqrt.(second ./ (1-.99^i)) .+ 1e-8)
    end
    return mu, exp.(log_sigma)
end

weight_ess(w) = sum(w)^2 / sum(abs2, w)
function smc(m, kernel, quad, laplace, rng, particles)
    x, precision = laplace[1:2]
    draws = approx_draws(m, laplace, rng, particles)
    function log_ratio(y)
        dev = y - x
        return marginal(m, kernel, quad, y; derivatives=0) + dot(dev, precision*dev)/2
    end
    ratios = map(log_ratio, eachcol(draws))
    ancestors = collect(1:particles)
    temperature = 0.0
    min_ess, accepted, stages = float(particles), 0, 0
    for stage in 1:16
        function weights(t)
            log_w = (t-temperature) .* ratios
            return exp.(log_w .- maximum(log_w))
        end
        next_t = 1.0
        if weight_ess(weights(1.0)) < .7*particles
            lo, hi = temperature, 1.0
            for _ in 1:22
                mid = (lo + hi)/2
                if weight_ess(weights(mid)) < .7*particles
                    hi = mid
                else
                    lo = mid
                end
            end
            next_t = lo
        end
        w = weights(next_t)
        min_ess = min(min_ess, weight_ess(w))
        cumulative = cumsum(w ./ sum(w))
        selected = searchsortedfirst.(Ref(cumulative), (rand(rng) .+ (0:particles-1))/particles)
        draws = draws[:, selected]
        ratios = ratios[selected]
        ancestors = ancestors[selected]
        proposals = approx_draws(m, laplace, rng, particles)
        for i in 1:particles
            ratio = log_ratio(view(proposals, :, i))
            if log(rand(rng)) < next_t*(ratio-ratios[i])
                draws[:, i] = proposals[:, i]
                ratios[i] = ratio
                accepted += 1
            end
        end
        temperature = next_t
        stages = stage
        temperature == 1.0 && break
    end
    return draws, (; temperature, min_ess, ancestors=length(unique(ancestors)),
                   acceptance=accepted/(stages*particles), stages)
end

function export_draws(file, m, fixtures, chain, state)
    state = center(m, state)
    for x in eachcol(state)
        contrasts = Float64[m.slp*x[end-1], m.slr*x[end]]
        values = Float64[]
        for (h, a, _) in eachrow(fixtures)
            h, a = h+1, a+1
            append!(contrasts, [m.so*(x[h]-x[a]), m.sd*(x[m.n+h]-x[m.n+a]),
                                m.st*(x[2*m.n+h]-x[2*m.n+a])])
            lp = m.lp0 + m.ap + m.slp*x[end-1] + m.st*(x[2*m.n+h]+x[2*m.n+a])/2
            lr = m.lr0 + m.ar + m.slr*x[end]
            append!(values, [lp, lr + m.so*x[h]-m.sd*x[m.n+a], lr + m.so*x[a]-m.sd*x[m.n+h]])
        end
        println(file, join((chain, contrasts..., values...), '\t'))
    end
end

function numerical_hmc(m, kernel, quad, laplace, rng; warmup=350, samples=1200)
    x, _, factor, correction, _ = laplace
    # Whiten the sparse Gaussian geometry, including an independent unit
    # normal on the three ancillary dimensions removed by the constraint.
    null_basis = Matrix(qr(sparse(factor.L)' * correction[factor.p, :]).Q)[:, 1:3]
    function target(z)
        noise = factor.UP \ z
        y = x + noise - correction*(m.constraints'noise)
        density, grad = marginal(m, kernel, quad, y; derivatives=1)
        gauge = null_basis'z
        return density - sum(abs2, gauge)/2,
            factor.PtL \ (grad - m.constraints*(correction'grad)) - null_basis*gauge, y
    end
    z = randn(rng, m.d)
    density, grad, y = target(z)
    values = Matrix{Float64}(undef, m.d, samples)
    log_step, step_sum, acceptance, divergences = log(.25), 0.0, 0.0, 0
    for i in 1:warmup+samples
        p = randn(rng, m.d)
        energy = sum(abs2, p)/2 - density
        zp, dp, gp, yp = copy(z), density, grad, y
        step = exp(log_step) * (.85 + .30*rand(rng))
        for _ in 1:rand(rng, 3:7)
            p += step/2 .* gp
            zp += step .* p
            dp, gp, yp = target(zp)
            isfinite(dp) || break
            p += step/2 .* gp
        end
        delta = sum(abs2, p)/2 - dp - energy
        probability = isfinite(delta) ? exp(min(0, -delta)) : 0.0
        if rand(rng) < probability
            z, density, grad, y = zp, dp, gp, yp
        end
        if i <= warmup
            log_step = clamp(log_step + .18/sqrt(1+(i-1)/30) * (probability-.8), -12, 0)
            if i > warmup ÷ 2
                step_sum += log_step
            end
            if i == warmup
                log_step = step_sum / (warmup - warmup ÷ 2)
            end
        else
            acceptance += probability
            divergences += !isfinite(delta) || abs(delta) > 1000
            values[:, i-warmup] = y
        end
    end
    return values, acceptance/samples, divergences
end

function main(dir, library, mode="approximate")
    m = read_model(dir)
    fixtures = readdlm(joinpath(dir, "fixtures.tsv"), Int)
    kernel = dlsym(dlopen(library), :s05_marginal)
    quadrature(order) = gauss_hermite(order, hypot(m.sg, m.se/sqrt(2)), m.se/sqrt(2))
    q = quadrature(7)
    laplace = nothing
    elapsed = @elapsed laplace = mode_fit(m, kernel, q)
    println("sparse Newton seconds ", elapsed, ", iterations ", laplace[end],
            ", precision/factor nnz ", nnz(laplace[2].data), "/", nnz(sparse(laplace[3].L)))
    if mode == "profile"
        open(joinpath(dir, "profile.tsv"), "w") do out
            println(out, "cold\t", elapsed)
            for _ in 1:5
                t = @elapsed mode_fit(m, kernel, q)
                println(out, "warm\t", t)
            end
        end
        return
    end
    if mode == "numerical"
        open(joinpath(dir, "numerical.log.tsv"), "w") do metrics
            open(joinpath(dir, "numerical.tsv"), "w") do output
                println(metrics, "mode_fit\t", elapsed)
                for chain in 0:3
                    rng = Xoshiro(88193 + chain)
                    seconds = @elapsed draws, acceptance, divergences = numerical_hmc(m, kernel, q, laplace, rng)
                    println(metrics, "chain\t", seconds, '\t', acceptance, '\t', divergences)
                    flush(metrics)
                    export_draws(output, m, fixtures, chain, draws)
                end
            end
        end
        return
    end
    open(joinpath(dir, "approximation.tsv"), "w") do metrics
        println(metrics, "laplace_fit\t", elapsed, '\t', laplace[end], '\t',
                nnz(laplace[2].data), '\t', nnz(sparse(laplace[3].L)))
        state = laplace[1]
        for x in (zeros(m.d), state, vec(approx_draws(m, laplace, Xoshiro(237), 1)))
            exact, grad = marginal(m, kernel, quadrature(17), x; derivatives=1)
            for order in (5, 7, 9, 13)
                t = @elapsed actual, approximate = marginal(m, kernel, quadrature(order), x; derivatives=1)
                println(metrics, "quadrature\t", order, '\t', abs(actual-exact), '\t',
                        norm(approximate-grad, Inf), '\t', t)
            end
        end
        for method in ("laplace", "vi", "smc")
            open(joinpath(dir, method*".tsv"), "w") do file
                for r in 0:3
                    rng = Xoshiro(72193 + r)
                    if method == "laplace"
                        t = @elapsed state = approx_draws(m, laplace, rng, 2400)
                        println(metrics, "laplace\t", t)
                    elseif method == "vi"
                        t = @elapsed mu, scale = mean_field(m, kernel, q, laplace, rng)
                        state = mu .+ scale .* randn(rng, m.d, 2400)
                        println(metrics, "vi\t", t)
                    else
                        t = @elapsed state, diagnostics = smc(m, kernel, q, laplace, rng, 256)
                        println(metrics, "smc\t", t, '\t', join(values(diagnostics), '\t'))
                    end
                    flush(metrics)
                    export_draws(file, m, fixtures, r, state)
                end
            end
        end
    end
end

main(ARGS...)
