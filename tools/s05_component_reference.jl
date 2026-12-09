# Independent bivariate rectangle sums, using Julia's bundled MPFR at 256 bits.
# Input rows are the two log-score means followed by each row of L chol(C).
setprecision(BigFloat, 256)

function erfc_mp(x)
    out = BigFloat()
    ccall((:mpfr_erfc, Base.MPFR.libmpfr), Cint,
          (Ref{BigFloat}, Ref{BigFloat}, Cint), out, x, 0)
    out
end

const ROOT2 = sqrt(big"2")
const NORMALIZER = sqrt(big"2" * BigFloat(pi))
const RADIUS = big"16"
const CONDITIONAL_RADIUS = big"18"
survival(z) = erfc_mp(z / ROOT2) / 2
density(z) = exp(-z*z/2) / NORMALIZER

function normal_interval(a,b)
    if b <= 0
        return normal_interval(-b,-a)
    elseif a >= 0
        return survival(a) - survival(b)
    end
    return 1 - survival(-a) - survival(b)
end

# Compute Gauss–Legendre nodes and weights from the Legendre recurrence.
# This independently integrates each rectangle, with a second quadrature order.
function rule(n)
    result = Tuple{BigFloat,BigFloat}[]
    for i in 1:div(n,2)
        x = cos(BigFloat(pi) * (i-big"0.25") / (n+big"0.5"))
        derivative = big"0"
        for _ in 1:64
            left, mid = big"1", x
            for k in 2:n
                left, mid = mid, ((2*k-1)*x*mid-(k-1)*left)/k
            end
            derivative = n*(left-x*mid)/(1-x*x)
            step = mid/derivative
            x -= step
            abs(step) < big"1e-73" && break
        end
        push!(result,(x,2/((1-x*x)*derivative^2)))
    end
    result
end

function rectangle(lo, hi, lower, upper, rho, sd, quadrature)
    lo, hi = max(-RADIUS,lo), min(RADIUS,hi)
    hi <= lo && return big"0"
    iszero(rho) && return normal_interval(lo,hi)*normal_interval(lower,upper)
    # The event throughout a discarded cell section has conditional mass
    # bounded by SF(18). The conditioning intervals of each sum are disjoint.
    shift_lo, shift_hi = extrema((rho*lo,rho*hi))
    if (upper-shift_lo)/sd < -CONDITIONAL_RADIUS || (lower-shift_hi)/sd > CONDITIONAL_RADIUS
        return big"0"
    end
    # Piecewise composite rule resolves sharp conditional transitions.
    cuts = [lo,hi]
    for endpoint in (lower,upper), scale in (-12,-6,-3,0,3,6,12)
        point = (endpoint+scale*sd)/rho
        lo < point < hi && push!(cuts,point)
    end
    sort!(unique!(cuts))
    value = big"0"
    for (a,b) in zip(cuts,cuts[2:end])
        pieces = max(1,ceil(Int,(b-a)/big"0.5"))
        width = (b-a)/pieces
        half = width/2
        for j in 1:pieces
            mid = a + (j-big"0.5")*width
            for (node,weight) in quadrature
                for x in (mid-half*node,mid+half*node)
                    value += half*weight*density(x)*normal_interval((lower-rho*x)/sd,(upper-rho*x)/sd)
                end
            end
        end
    end
    value
end

edge(k) = iszero(k) ? BigFloat(-Inf) : log(BigFloat(k))

function scores(m,s,rho,quadrature)
    wins, ties, means = zeros(BigFloat,2), zeros(BigFloat,2), zeros(BigFloat,2)
    conditional_sd = sqrt(1-rho*rho)
    for side in 1:2
        other = 3-side
        # Sum the bivariate rectangles with a FIXED WINNER bin and all lower
        # opponent scores in one column union. This reverses the native slicing.
        limit = floor(Int, exp(m[side]+RADIUS*s[side]))
        first = floor(Int,exp(m[side]-RADIUS*s[side]))
        result = big"0"
        for k in first:limit
            l = (edge(k)-m[side])/s[side]
            h = (edge(k+1)-m[side])/s[side]
            below = (edge(k)-m[other])/s[other]
            above = (edge(k+1)-m[other])/s[other]
            result += rectangle(l,h,BigFloat(-Inf),below,rho,conditional_sd,quadrature)
            ties[side] += rectangle(l,h,below,above,rho,conditional_sd,quadrature)
        end
        wins[side] = result + ties[side]/2
        k = 1
        while true
            means[side] += survival((edge(k)-m[side])/s[side])
            v = s[side]^2
            remainder = exp(m[side]+v/2)*survival((edge(k+1)-m[side]-v)/s[side])
            remainder < big"1e-22" && break
            k += 1
            k <= 100000 || error("High-precision mean work limit")
        end
    end
    tie = sum(ties)/2
    return [log(wins[1]),log(wins[2]),means[1]+tie/2,means[2]+tie/2,log(tie)]
end

rules = (rule(16),rule(32))
for line in eachline(stdin)
    fields = split(line)
    name = first(fields)
    row = parse.(BigFloat,fields[2:end])
    m = row[1:2]
    h, a = row[3:5], row[6:8]
    s = [sqrt(sum(abs2,h)),sqrt(sum(abs2,a))]
    rho = sum(h.*a)/(s[1]*s[2])
    outputs = [scores(m,s,rho,q) for q in rules]
    # Combined 16-sigma marginal clipping and 18-sigma pruning omit < 1.3e-57.
    all(abs.(outputs[1].-outputs[2]) .< big"1e-15") || error("Reference quadrature discrepancy for $name")
    println(join([name; string.(outputs[2])]," "))
    flush(stdout)
end
