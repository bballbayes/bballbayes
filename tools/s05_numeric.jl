# Float64 SVD diagnostics and independent Julia count-kernel benchmark.
using LinearAlgebra

function helmert(n)
    basis = zeros(n, n - 1)
    for j in 1:n-1
        value = inv(sqrt(j * (j + 1)))
        basis[1:j, j] .= value
        basis[j + 1, j] = -j * value
    end
    return basis
end

function summarize(name, X)
    values = svdvals(X)
    leading = first(values)
    tol = max(size(X)...) * eps(Float64) * leading
    numerical_rank = count(>(tol), values)
    weights = abs2.(values) ./ sum(abs2, values)
    effective_rank = exp(-sum(x * log(x) for x in weights if x > 0))
    condition = numerical_rank == size(X, 2) ? leading / last(values) : Inf
    finite_subspace = numerical_rank > 0 ? leading / values[numerical_rank] : Inf
    println(name, '\t', join((size(X, 1), size(X, 2), numerical_rank, tol, effective_rank,
            condition, finite_subspace, leading, last(values)), '\t'))
    println(name, "_values\t", join(values, ','))
end

function diagnose(n, file, drift)
    rows = map(split, readlines(file))
    basis = helmert(n)
    span = n - 1
    P = zeros(length(rows), span + drift)
    Q = zeros(2 * length(rows), 2 * span + 2 + drift)
    for (k, row) in enumerate(rows)
        h, a, known = parse.(Int, row[1:3])
        pace_innovation = parse(Float64, row[4])
        P[k, 1:span] .= (basis[h, :] + basis[a, :]) / 2
        if drift
            P[k, end] = 1
        end
        for (i, j, sign) in ((h, a, 1), (a, h, -1))
            index = 2 * k - (sign == 1)
            Q[index, 1:span] .= basis[i, :]
            Q[index, span+1:2*span] .= -basis[j, :]
            Q[index, 2*span+1] = sign * known
            Q[index, 2*span+2] = pace_innovation
            if drift
                Q[index, end] = 1
            end
        end
    end
    summarize("pace", P)
    summarize("efficiency", Q)
    for (name, design) in (("pace_unit_columns", P), ("efficiency_unit_columns", Q))
        norms = vec(sqrt.(sum(abs2, design; dims=1)))
        summarize(name, design ./ reshape(ifelse.(norms .> 0, norms, 1), 1, :))
    end
end

function normalizer(h, a)
    # The benchmark's typical basketball rates have x >= 80.
    x = 2 * sqrt(h) * sqrt(a)
    b0, b1, t0, t1 = 1.0, 1.0, 1.0, 1.0
    for j in 1:14
        odd = Float64((2*j - 1)^2)
        t0 *= odd / (8 * x * j)
        t1 *= (odd - 4) / (8 * x * j)
        b0 += t0
        b1 += t1
    end
    logtie = -(sqrt(h) - sqrt(a))^2 - 0.5 * log(2*pi*x) + log(b0)
    mass = -expm1(logtie)
    factor = exp(logtie) / mass
    moment = x / 2 * b1 / b0
    return log(mass), factor * (moment - h), factor * (moment - a)
end

function batch!(output, input)
    for i in eachindex(input)
        output[i] = normalizer(input[i]...)
    end
end

function benchmark(n)
    input = [(40.0 + (i * 17 % 5000) / 100, 40.0 + (i * 37 % 5000) / 100) for i in 0:n-1]
    output = Vector{NTuple{3,Float64}}(undef, n)
    first_s = @elapsed batch!(output, input)
    repeat_s = @elapsed for _ in 1:5
        batch!(output, input)
    end
    println("pairs=", n, " first_seconds=", first_s, " warm_seconds=", repeat_s / 5,
            " checksum=", sum(sum, output))
    println("first_value=", output[1], " middle_value=", output[(n+1)÷2], " last_value=", output[end])
end

if ARGS[1] == "benchmark"
    benchmark(parse(Int, ARGS[2]))
else
    diagnose(parse(Int, ARGS[2]), ARGS[3], ARGS[4] == "drift")
end
