#pragma pack_matrix(column_major)

cbuffer FrameCB : register(b0) {
    float4x4 uViewProj;
    float4x4 uModel;
    float4   uTint;       // xyz = multiply tint, w = alpha
    float4   uEmission;   // xyz = spirit glow emission, w = ink extrude thickness
};

cbuffer BonesCB : register(b1) {
    float4x4 uBones[48];
};

Texture2D    tDiffuse : register(t0);
SamplerState sLinear  : register(s0);

struct SkinnedVSIn {
    float3 pos   : POSITION;
    float3 nrm   : NORMAL;
    float2 uv    : TEXCOORD0;
    uint4  jidx  : BLENDINDICES;
    float4 jw    : BLENDWEIGHT;
};

struct SkinnedPSIn {
    float4 svPos  : SV_POSITION;
    float3 wNrm   : NORMAL;
    float2 uv     : TEXCOORD0;
};

void SkinVertex(SkinnedVSIn v, out float3 localPos, out float3 localNrm) {
    float4 p = float4(v.pos, 1.0);
    float3 n = v.nrm;

    float4x4 m0 = uBones[v.jidx.x];
    float4x4 m1 = uBones[v.jidx.y];
    float4x4 m2 = uBones[v.jidx.z];
    float4x4 m3 = uBones[v.jidx.w];

    float4 sp = mul(m0, p) * v.jw.x
              + mul(m1, p) * v.jw.y
              + mul(m2, p) * v.jw.z
              + mul(m3, p) * v.jw.w;

    float3 sn = mul((float3x3)m0, n) * v.jw.x
              + mul((float3x3)m1, n) * v.jw.y
              + mul((float3x3)m2, n) * v.jw.z
              + mul((float3x3)m3, n) * v.jw.w;

    localPos = sp.xyz;
    float lenN = length(sn);
    localNrm = (lenN > 1e-5) ? (sn / lenN) : float3(0.0, 1.0, 0.0);
}

SkinnedPSIn vs_cel(SkinnedVSIn v) {
    SkinnedPSIn o;
    float3 lPos, lNrm;
    SkinVertex(v, lPos, lNrm);

    float4 wPos = mul(uModel, float4(lPos, 1.0));
    o.svPos = mul(uViewProj, wPos);
    o.wNrm  = normalize(mul((float3x3)uModel, lNrm));
    o.uv    = v.uv;
    return o;
}

float4 ps_cel(SkinnedPSIn i, bool isFrontFace : SV_IsFrontFace) : SV_TARGET {
    float3 N = normalize(i.wNrm);
    if (!isFrontFace) {
        N = -N;
    }

    // Orthographic camera looks along -Z, so view vector from surface toward camera is +Z!
    float3 V = float3(0.0, 0.0, 1.0);
    // Exact key light direction matching SceneKit eulerAngles(-0.42, 0.30, 0.0)
    float3 L = normalize(float3(0.2698, 0.4078, 0.8723));

    float ndotl = dot(N, L);
    float hiBand = smoothstep(0.06, 0.24, ndotl);
    float shBand = smoothstep(-0.36, -0.06, ndotl);
    float upAO   = smoothstep(-0.85, 0.25, N.y);

    float3 shadowCol = float3(0.71, 0.80, 0.91);
    float3 midCol    = float3(0.92, 0.96, 1.00);
    float3 hiCol     = float3(1.04, 1.04, 1.04);

    float3 ramp = lerp(shadowCol, midCol, shBand * (0.68 + 0.32 * upAO));
    ramp = lerp(ramp, hiCol, hiBand);

    float ndotv = clamp(abs(dot(N, V)), 0.0, 1.0);
    // Crisp internal anime crease ink along grazing 3D limb contours
    float creaseInk = 1.0 - smoothstep(0.14, 0.37, ndotv);
    float3 inkTint = float3(0.24, 0.34, 0.48);

    float rim = pow(1.0 - ndotv, 3.2) * max(0.0, ndotl + 0.35) * 0.22;

    float3 keyLight = float3(0.65, 0.65, 0.65);
    float3 ambLight = float3(0.56, 0.56, 0.56) * float3(0.94, 0.97, 1.00);
    float3 celDiffuse = lerp(keyLight * ramp, inkTint, creaseInk * 0.58)
                      + float3(0.55, 0.94, 1.00) * rim;

    float3 albedo = tDiffuse.Sample(sLinear, i.uv).rgb * uTint.rgb;
    float3 color = albedo * (ambLight + celDiffuse) + uEmission.rgb;
    color = saturate(color);

    // Premultiplied alpha for DirectComposition
    return float4(color, 1.0);
}

// Per-Limb Inverted-Hull Anime Ink Shell (1.7mm extrusion along skinned smooth normal!)
SkinnedPSIn vs_ink(SkinnedVSIn v) {
    SkinnedPSIn o;
    float3 lPos, lNrm;
    SkinVertex(v, lPos, lNrm);

    lPos += lNrm * uEmission.w;
    float4 wPos = mul(uModel, float4(lPos, 1.0));
    o.svPos = mul(uViewProj, wPos);
    o.wNrm  = lNrm;
    o.uv    = v.uv;
    return o;
}

float4 ps_ink(SkinnedPSIn i) : SV_TARGET {
    // Cool indigo anime outline (#2E4563)
    return float4(0.18, 0.27, 0.39, 1.0);
}

// ----------------------------------------------------------------------------
// 2D Overlay / Contact Shadow / Sparkles / Debug HUD Shader
// ----------------------------------------------------------------------------
struct OverlayVSIn {
    float2 pos   : POSITION;   // NDC x, y
    float2 uv    : TEXCOORD0;  // local [-1,1] for soft ellipse, or (0,0) for solid
    float4 color : COLOR0;     // straight RGBA
};

struct OverlayPSIn {
    float4 svPos : SV_POSITION;
    float2 uv    : TEXCOORD0;
    float4 color : COLOR0;
};

OverlayPSIn vs_overlay(OverlayVSIn v) {
    OverlayPSIn o;
    o.svPos = float4(v.pos.x, v.pos.y, 0.0, 1.0);
    o.uv    = v.uv;
    o.color = v.color;
    return o;
}

float4 ps_overlay(OverlayPSIn i) : SV_TARGET {
    float a = i.color.a;
    // Soft contact shadow mode when uv.x or uv.y is non-zero and length <= 2
    if (i.uv.x > 5.0) {
        // Solid flat primitive (uv sentinel = (10, 10))
    } else {
        float r2 = dot(i.uv, i.uv);
        if (r2 >= 1.0) discard;
        a *= smoothstep(1.0, 0.15, r2);
    }
    // Premultiplied alpha output
    return float4(i.color.rgb * a, a);
}
