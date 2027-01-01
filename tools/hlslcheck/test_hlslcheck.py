"""Tests for hlslcheck: hand-written .efkmat files, portable and GLSL-only. Windows only (d3dcompiler_47)."""
import argparse
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hlslcheck as H  # noqa: E402

TAIL = ('$F3$ worldPositionOffset = $F3$(0.0,0.0,0.0);\n$F3$ baseColor = $F3$(0.0,0.0,0.0);\n'
        '$F1$ metallic = 0.0;\n$F1$ roughness = 1.0;\n$F1$ ambientOcclusion = 1.0;\n$F1$ opacityMask = 1.0;\n'
        '$F1$ refraction = 1.0;\n')


def efkmat(code, textures=('tex0',), uniforms=('Tint',), cd=(2, 2), required=(), refraction=0):
    """A minimal version-1710 .efkmat: PRM_ (custom data, required built-ins, textures, uniforms) + GENE."""
    def i32(*v):
        return struct.pack('<%di' % len(v), *v)

    def s(x):
        b = x.encode() + b'\0'
        return i32(len(b)) + b
    prm = i32(1, 0, refraction, cd[0], cd[1], len(required), *required, len(textures))
    for k, t in enumerate(textures):
        prm += s(t) + s(t) + s('') + i32(k, k, 1, 1, 0)
    prm += i32(len(uniforms))
    for k, u in enumerate(uniforms):
        prm += s(u) + s(u) + i32(k * 4, k, 4) + struct.pack('<4f', 0, 0, 0, 0)
    prm += i32(0, 0)                                        # gradients, fixed gradients
    gene = s(code + TAIL)
    return (b'EFKM' + i32(1710) + b'\0' * 8 + b'PRM_' + i32(len(prm)) + prm + b'GENE' + i32(len(gene)) + gene)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--work', required=True)
    a = ap.parse_args()
    work = Path(a.work)
    work.mkdir(parents=True, exist_ok=True)
    fails = 0

    def check(name, ok, detail=''):
        nonlocal fails
        fails += not ok
        print('%s %s%s' % ('ok  ' if ok else 'FAIL', name, '' if ok else '  ' + str(detail)))

    portable = ('$F4$ c = $TEX_P0$uv1$TEX_S0$;\n'
                '$F3$ k = LERP($F3$(0.0,0.0,0.0), c.xyz * vcolor.xyz, step($F3$(0.5,0.5,0.5), c.xyz));\n'
                '$F1$ f = FRAC(customData1.x + $TIME$) * customData2.y + Tint.x;\n'
                '$F3$ emissive = k * f;\n$F1$ opacity = c.w * vcolor.w;\n')
    background = ('$F4$ b = efk_background_texture.Sample(efk_background_sampler, screenUV);\n'
                  '$F3$ emissive = b.xyz * Tint.xyz;\n$F1$ opacity = vcolor.w;\n')
    redirect = ('$F4$ bkOut = efk_background_texture.SampleLevel(efk_background_sampler, screenUV, 0.0);\n'
                'bkOut.xyz = 1.0 - bkOut.xyz;\n'
                '#define Sample(s, u) SampleLevel(s, u, 0.0) * 0.0 + bkOut\n'
                '$F3$ emissive = $F3$(0.0,0.0,0.0) * Tint.xyz;\n$F1$ opacity = vcolor.w;\n')
    cases = {   # name: (file, expected status, a word the compiler error must contain)
        'portable': (efkmat(portable), 'ok', ''),
        'mix': (efkmat(portable.replace('LERP(', 'mix(')), 'FAIL', 'mix'),
        'fract': (efkmat(portable.replace('FRAC(', 'fract(')), 'FAIL', 'fract'),
        'one-value constructor': (efkmat(portable.replace('$F3$(0.0,0.0,0.0), c.xyz', '$F3$(0.0), c.xyz')), 'FAIL',
                                  'constructor'),
        'two-argument atan': (efkmat(portable.replace('FRAC(customData1.x + $TIME$)', 'atan(uv1.y, uv1.x)')), 'FAIL',
                              'atan'),
        'greaterThanEqual': (efkmat(portable.replace('step($F3$(0.5,0.5,0.5), c.xyz)',
                                                     '$F3$(greaterThanEqual(c.xyz, $F3$(0.5,0.5,0.5)))')), 'FAIL',
                             'greaterThanEqual'),
        'custom data 3 is a float3': (efkmat(portable.replace('customData1.x', 'customData1.z'), cd=(3, 2)), 'ok', ''),
        'custom data 2 has no .z': (efkmat(portable.replace('customData1.x', 'customData1.z'), cd=(2, 2)), 'FAIL',
                                    'subscript'),
        'undeclared uniform': (efkmat(portable, uniforms=()), 'FAIL', 'Tint'),
        'built-in gradient is skipped': (efkmat(portable, required=(1,)), 'SKIP', ''),
        # the editor's model vertex shader declares 'float4 uv': a local of that name fails there only
        'local uv (model vertex shader)': (efkmat('$F2$ uv = uv1;\n' + portable.replace('$TEX_P0$uv1', '$TEX_P0$uv')),
                                           'FAIL', 'model vertex shader'),
        'local ptuv is fine': (efkmat('$F2$ ptuv = uv1;\n' + portable.replace('$TEX_P0$uv1', '$TEX_P0$ptuv')), 'ok', ''),
        'local matModel (model vertex shader)': (efkmat('$F1$ matModel = 1.0;\n' + portable), 'FAIL', 'model vertex shader'),
        # every generated shader declares the background and depth textures, refraction or not
        'reads efk_background': (efkmat(background), 'ok', ''),
        'reads efk_depth': (efkmat(background.replace('efk_background', 'efk_depth')), 'ok', ''),
        'refraction flag, reads efk_background': (efkmat(background, refraction=1), 'ok', ''),
        # a refraction material's pass 0 ends with the generator's refraction code, its locals and cameraMat
        'refraction: local dir (refraction pixel shader)': (efkmat('$F3$ dir = $F3$(0.0,0.0,1.0);\n' + background,
                                                                   refraction=1), 'FAIL', 'refraction pixel shader'),
        'no refraction: local dir is fine': (efkmat('$F3$ dir = $F3$(0.0,0.0,1.0);\n' + background), 'ok', ''),
        'cameraMat without the refraction flag': (efkmat(background.replace('vcolor.w', 'cameraMat[0].x')), 'FAIL',
                                                  'cameraMat'),
        # pass 1 of a refraction material is the normal shader: no cameraMat there either
        'refraction: cameraMat in pass 1': (efkmat(background.replace('vcolor.w', 'cameraMat[0].x'), refraction=1),
                                            'FAIL', 'pixel shader'),
        # the backdrop-read prototype (out/edits/bd2-backdrop-read-20261018, scratch/backmat.py): pass 0 sends its
        # own result through the ending's background fetch with a preprocessor redirect
        'refraction: redirected background fetch': (efkmat(redirect, refraction=1), 'ok', ''),
        # traps.py: an integer literal in float code compiles as HLSL but GLSL ES (the game) refuses it (2026-11-15)
        'trap: integer literal': (efkmat(portable.replace('k * f;', 'k * f * 223;')), 'FAIL', 'int-literal'),
        'trap: the same as a float literal is fine': (efkmat(portable.replace('k * f;', 'k * f * 223.0;')), 'ok', ''),
    }
    for k, (name, (data, want, word)) in enumerate(cases.items()):
        p = work / (re.sub(r'[^A-Za-z0-9.()-]+', '_', name) + '.efkmat')
        p.write_bytes(data)
        try:
            got, msg = H.check(p)
        except H.wincache.Unavailable as e:          # off Windows: d3dcompiler results come from a Windows run
            if k == 0:
                print('skipped: needs Windows (no stored d3dcompiler results; run this suite once on Windows)')
                return 0
            got, msg = 'N/A', str(e)
        check(name + ' -> ' + want, got == want and word in msg, (got, msg))
    info = H.parse_efkmat(cases['portable'][0])
    check('parse: textures, uniforms, custom data', info['textures'][0]['name'] == 'tex0'
          and info['uniforms'] == ['Tint'] and (info['cd1'], info['cd2']) == (2, 2) and not info['refraction'], info)
    refr = H.parse_efkmat(cases['refraction flag, reads efk_background'][0])
    check('parse: refraction flag', refr['refraction'], refr)
    src = H.to_hlsl(refr, refraction=True)
    check('refraction pixel shader ends with the background read',
          'efk_background_texture.Sample(efk_background_sampler, distortUV)' in src and 'cameraMat' in src, src[-400:])
    rc = H.main([str(work)])
    check('exit code 1 when a material fails', rc == 1, rc)
    test_traps(check)
    print('%d failure(s)' % fails)
    return 1 if fails else 0


def test_traps(check):
    """traps.py on code alone (no compiler): each known trap found, its fixed form not, and no false alarm on literals
    GLSL ES accepts (exponents, array indices, int declarations, comments)."""
    import traps as T
    un = ('$F4$ vin1 = $F4$(normalize(normalize(worldNormal) + 5.369427 * dot(normalize(worldNormal), $F3$(0.0, 0.0, 1.0))'
          ' * $F3$(0.0, 0.0, 1.0)), 1.0);\n')
    raw = '$F4$ vin8 = $F4$(step(0.0, dot(normalize(worldNormal), normalize(cameraPosition.xyz - worldPos))), 0.0, 0.0, 0.0);\n'
    fixed = ('$F4$ vin8 = $F4$(step(0.0, dot((normalize(worldNormal) + 39.57 * dot(normalize(worldNormal), $F3$(0.0, 0.0, 1.0))'
             ' * $F3$(0.0, 0.0, 1.0)), normalize(cameraPosition.xyz - worldPos))), 0.0, 0.0, 0.0);\n')
    kinds = lambda code: sorted(set(t for t, _ in T.check_code(code)))
    check('trap: facing test on the squashed worldNormal in an unsquashing material', kinds(un + raw) == ['facing-squash'],
          kinds(un + raw))
    check('trap: facing test on the drawn surface\'s normal is fine', kinds(un + fixed) == [], kinds(un + fixed))
    check('trap: the raw facing test without a depth squash is fine', kinds(raw) == [], kinds(raw))
    for code, want in (('$F1$ a = vcolor.x * 223;', ['int-literal']), ('$F1$ a = pow(vcolor.x, 2);', ['int-literal']),
                       ('$F1$ a = 2 * vcolor.x;', ['int-literal']), ('$F1$ a = 1.17459e-06 * vcolor.x - 4.2e+3;', []),
                       ('$F1$ a = r[2].x * 2.0;', []), ('int i = 3;', []), ('// slots: (2, 2)', []),
                       ('$F4$ c = $TEX_P0$uv1$TEX_S0$;', []), ('$F1$ a = vcolor.x * 1.80;', [])):
        check('trap: %r -> %s' % (code, want or 'none'), kinds(code) == want, kinds(code))
    # 2026-11-23: GLSL ES 3.00 texture calls; the game compiles GLSL ES 1.00 and the material draws flat quads
    # (fire probes of an OT2 study skill). TEX2D with a bias and a macro over the engine's own expansion are fine.
    for code, want in (('#ifdef TEX2D\ntx3 = textureLod(efk_t5, GetUV(r2.xy), 0.0);\n#endif', ['glsl3-call']),
                       ('tx3 = textureGrad(efk_t5, uv, dFdx(uv), dFdy(uv));', ['glsl3-call']),
                       ('$F4$ c = texelFetch(efk_t2, ip, lv);', ['glsl3-call']),
                       ('$F4$ c = texture(efk_t2, uv);', ['glsl3-call']),
                       ('#ifdef TEX2D\ntx0 = TEX2D(efk_t2, GetUV(r2.xy), -0.76);\n#endif', []),
                       ('#define texture(s,u) texture(s,u,-100.0)\ngdOx = $TEX_P3$uv$TEX_S3$.x;\n#undef texture', []),
                       ('$F1$ mytexture = 1.0; // texture(a, b) in a comment', []),
                       # 2026-12-31: bit-pattern calls (one effect's floor glow, refused only by the game's compiler)
                       ('r4.w = (-(float(0.0 < asint(0.0))));', ['bit-cast']), ('$F1$ a = asfloat(r0.x);', ['bit-cast']),
                       ('$F1$ a = floatBitsToInt(r0.x);', ['bit-cast']), ('r4.w = 0.0;', []), ('$F1$ casint = 1.0;', [])):
        check('trap: %r -> %s' % (code.replace('\n', ' / '), want or 'none'), kinds(code) == want, kinds(code))


if __name__ == '__main__':
    sys.exit(main())
