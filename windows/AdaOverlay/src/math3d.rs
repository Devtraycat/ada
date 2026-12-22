//! Lightweight, zero-dependency 3D math matching SceneKit/simd right-handed conventions.
//! Canonical space: +X forward, +Y up, +Z right.

use std::ops::{Add, Div, Mul, Neg, Sub};

#[derive(Debug, Clone, Copy, Default, PartialEq)]
pub struct Vec3 {
    pub x: f32,
    pub y: f32,
    pub z: f32,
}

impl Vec3 {
    pub const ZERO: Self = Self { x: 0.0, y: 0.0, z: 0.0 };
    pub const ONE: Self = Self { x: 1.0, y: 1.0, z: 1.0 };
    pub const X: Self = Self { x: 1.0, y: 0.0, z: 0.0 };
    pub const Y: Self = Self { x: 0.0, y: 1.0, z: 0.0 };
    pub const Z: Self = Self { x: 0.0, y: 0.0, z: 1.0 };

    #[inline]
    pub const fn new(x: f32, y: f32, z: f32) -> Self {
        Self { x, y, z }
    }

    #[inline]
    pub fn dot(self, rhs: Self) -> f32 {
        self.x * rhs.x + self.y * rhs.y + self.z * rhs.z
    }

    #[inline]
    pub fn cross(self, rhs: Self) -> Self {
        Self {
            x: self.y * rhs.z - self.z * rhs.y,
            y: self.z * rhs.x - self.x * rhs.z,
            z: self.x * rhs.y - self.y * rhs.x,
        }
    }

    #[inline]
    pub fn length(self) -> f32 {
        self.dot(self).sqrt()
    }

    #[inline]
    pub fn normalize(self) -> Self {
        let len = self.length();
        if len > 1e-8 {
            self / len
        } else {
            Self::ZERO
        }
    }
}

impl Add for Vec3 {
    type Output = Self;
    #[inline]
    fn add(self, rhs: Self) -> Self {
        Self::new(self.x + rhs.x, self.y + rhs.y, self.z + rhs.z)
    }
}

impl Sub for Vec3 {
    type Output = Self;
    #[inline]
    fn sub(self, rhs: Self) -> Self {
        Self::new(self.x - rhs.x, self.y - rhs.y, self.z - rhs.z)
    }
}

impl Neg for Vec3 {
    type Output = Self;
    #[inline]
    fn neg(self) -> Self {
        Self::new(-self.x, -self.y, -self.z)
    }
}

impl Mul<f32> for Vec3 {
    type Output = Self;
    #[inline]
    fn mul(self, rhs: f32) -> Self {
        Self::new(self.x * rhs, self.y * rhs, self.z * rhs)
    }
}

impl Div<f32> for Vec3 {
    type Output = Self;
    #[inline]
    fn div(self, rhs: f32) -> Self {
        let inv = 1.0 / rhs;
        Self::new(self.x * inv, self.y * inv, self.z * inv)
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Quat {
    pub x: f32,
    pub y: f32,
    pub z: f32,
    pub w: f32,
}

impl Default for Quat {
    fn default() -> Self {
        Self::IDENTITY
    }
}

impl Quat {
    pub const IDENTITY: Self = Self { x: 0.0, y: 0.0, z: 0.0, w: 1.0 };

    #[inline]
    pub fn from_axis_angle(axis: Vec3, angle: f32) -> Self {
        let n = axis.normalize();
        if n.length() < 1e-6 {
            return Self::IDENTITY;
        }
        let half = angle * 0.5;
        let (s, c) = half.sin_cos();
        Self {
            x: n.x * s,
            y: n.y * s,
            z: n.z * s,
            w: c,
        }
    }

    #[inline]
    pub fn normalize(self) -> Self {
        let len = (self.x * self.x + self.y * self.y + self.z * self.z + self.w * self.w).sqrt();
        if len > 1e-8 {
            let inv = 1.0 / len;
            Self {
                x: self.x * inv,
                y: self.y * inv,
                z: self.z * inv,
                w: self.w * inv,
            }
        } else {
            Self::IDENTITY
        }
    }

    #[inline]
    pub fn act(self, v: Vec3) -> Vec3 {
        let qv = Vec3::new(self.x, self.y, self.z);
        let t = qv.cross(v) * 2.0;
        v + t * self.w + qv.cross(t)
    }

    #[inline]
    pub fn slerp(self, mut other: Self, t: f32) -> Self {
        let mut dot = self.x * other.x + self.y * other.y + self.z * other.z + self.w * other.w;
        if dot < 0.0 {
            dot = -dot;
            other = Self {
                x: -other.x,
                y: -other.y,
                z: -other.z,
                w: -other.w,
            };
        }
        if dot > 0.9995 {
            return Self {
                x: self.x + (other.x - self.x) * t,
                y: self.y + (other.y - self.y) * t,
                z: self.z + (other.z - self.z) * t,
                w: self.w + (other.w - self.w) * t,
            }
            .normalize();
        }
        let theta_0 = dot.clamp(-1.0, 1.0).acos();
        let theta = theta_0 * t;
        let sin_theta = theta.sin();
        let sin_theta_0 = theta_0.sin();
        let s0 = theta.cos() - dot * sin_theta / sin_theta_0;
        let s1 = sin_theta / sin_theta_0;
        Self {
            x: self.x * s0 + other.x * s1,
            y: self.y * s0 + other.y * s1,
            z: self.z * s0 + other.z * s1,
            w: self.w * s0 + other.w * s1,
        }
        .normalize()
    }
}

impl Mul for Quat {
    type Output = Self;
    #[inline]
    fn mul(self, r: Self) -> Self {
        Self {
            x: self.w * r.x + self.x * r.w + self.y * r.z - self.z * r.y,
            y: self.w * r.y - self.x * r.z + self.y * r.w + self.z * r.x,
            z: self.w * r.z + self.x * r.y - self.y * r.x + self.z * r.w,
            w: self.w * r.w - self.x * r.x - self.y * r.y - self.z * r.z,
        }
    }
}

#[inline]
pub fn shortest_arc_quat(a: Vec3, b: Vec3) -> Quat {
    let la = a.length();
    let lb = b.length();
    if la <= 1e-5 || lb <= 1e-5 {
        return Quat::IDENTITY;
    }
    let u = a / la;
    let v = b / lb;
    let d = u.dot(v).clamp(-1.0, 1.0);
    if d > 0.9999 {
        return Quat::IDENTITY;
    }
    if d < -0.9999 {
        return Quat::from_axis_angle(Vec3::Z, std::f32::consts::PI);
    }
    let axis = u.cross(v).normalize();
    Quat::from_axis_angle(axis, d.acos())
}

/// Column-major 4x4 matrix (matches HLSL default `column_major` / `mul(M, v)` when uploaded directly).
#[repr(C)]
#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Mat4 {
    pub cols: [[f32; 4]; 4],
}

impl Default for Mat4 {
    fn default() -> Self {
        Self::IDENTITY
    }
}

impl Mat4 {
    pub const IDENTITY: Self = Self {
        cols: [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
    };

    #[inline]
    pub fn from_translation(t: Vec3) -> Self {
        Self {
            cols: [
                [1.0, 0.0, 0.0, 0.0],
                [0.0, 1.0, 0.0, 0.0],
                [0.0, 0.0, 1.0, 0.0],
                [t.x, t.y, t.z, 1.0],
            ],
        }
    }

    #[inline]
    pub fn from_trs(t: Vec3, q: Quat, s: Vec3) -> Self {
        let q = q.normalize();
        let xx = q.x * q.x;
        let yy = q.y * q.y;
        let zz = q.z * q.z;
        let xy = q.x * q.y;
        let xz = q.x * q.z;
        let yz = q.y * q.z;
        let wx = q.w * q.x;
        let wy = q.w * q.y;
        let wz = q.w * q.z;

        let c0 = [
            (1.0 - 2.0 * (yy + zz)) * s.x,
            (2.0 * (xy + wz)) * s.x,
            (2.0 * (xz - wy)) * s.x,
            0.0,
        ];
        let c1 = [
            (2.0 * (xy - wz)) * s.y,
            (1.0 - 2.0 * (xx + zz)) * s.y,
            (2.0 * (yz + wx)) * s.y,
            0.0,
        ];
        let c2 = [
            (2.0 * (xz + wy)) * s.z,
            (2.0 * (yz - wx)) * s.z,
            (1.0 - 2.0 * (xx + yy)) * s.z,
            0.0,
        ];
        let c3 = [t.x, t.y, t.z, 1.0];
        Self { cols: [c0, c1, c2, c3] }
    }

    /// Right-handed orthographic projection mapping:
    /// x in [left, right] -> [-1, 1]
    /// y in [bottom, top] -> [-1, 1]
    /// camera at z = cam_z looking along -Z, depth [near, far] -> Direct3D NDC [0, 1].
    #[inline]
    pub fn ortho_rh_d3d(left: f32, right: f32, bottom: f32, top: f32, cam_z: f32, near: f32, far: f32) -> Self {
        let sx = 2.0 / (right - left);
        let sy = 2.0 / (top - bottom);
        let tx = -(right + left) / (right - left);
        let ty = -(top + bottom) / (top - bottom);
        // View-space z_view = z_world - cam_z (negative in front of camera).
        // Depth d = -z_view = cam_z - z_world in [near, far].
        // z_ndc = (d - near) / (far - near) = (-z_world + cam_z - near) / (far - near).
        let sz = -1.0 / (far - near);
        let tz = (cam_z - near) / (far - near);
        Self {
            cols: [
                [sx, 0.0, 0.0, 0.0],
                [0.0, sy, 0.0, 0.0],
                [0.0, 0.0, sz, 0.0],
                [tx, ty, tz, 1.0],
            ],
        }
    }

    #[allow(dead_code)]
    #[inline]
    pub fn transform_point(self, p: Vec3) -> Vec3 {
        let c = self.cols;
        Vec3::new(
            c[0][0] * p.x + c[1][0] * p.y + c[2][0] * p.z + c[3][0],
            c[0][1] * p.x + c[1][1] * p.y + c[2][1] * p.z + c[3][1],
            c[0][2] * p.x + c[1][2] * p.y + c[2][2] * p.z + c[3][2],
        )
    }

    #[allow(dead_code)]
    #[inline]
    pub fn transpose(self) -> Self {
        let c = self.cols;
        Self {
            cols: [
                [c[0][0], c[1][0], c[2][0], c[3][0]],
                [c[0][1], c[1][1], c[2][1], c[3][1]],
                [c[0][2], c[1][2], c[2][2], c[3][2]],
                [c[0][3], c[1][3], c[2][3], c[3][3]],
            ],
        }
    }
}

impl Mul for Mat4 {
    type Output = Self;
    #[inline]
    fn mul(self, rhs: Self) -> Self {
        let a = self.cols;
        let b = rhs.cols;
        let mut out = [[0.0f32; 4]; 4];
        for j in 0..4 {
            for i in 0..4 {
                out[j][i] = a[0][i] * b[j][0]
                    + a[1][i] * b[j][1]
                    + a[2][i] * b[j][2]
                    + a[3][i] * b[j][3];
            }
        }
        Self { cols: out }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_quat_rotation_and_shortest_arc() {
        let q = shortest_arc_quat(Vec3::X, Vec3::Y);
        let r = q.act(Vec3::X);
        assert!((r.x).abs() < 1e-5);
        assert!((r.y - 1.0).abs() < 1e-5);
        assert!((r.z).abs() < 1e-5);
    }

    #[test]
    fn test_ortho_rh_d3d() {
        let vp = Mat4::ortho_rh_d3d(0.0, 5.0, 0.0, 3.0, 4.0, 0.05, 12.0);
        let center = vp.transform_point(Vec3::new(2.5, 1.5, 0.0));
        assert!(center.x.abs() < 1e-5);
        assert!(center.y.abs() < 1e-5);
        assert!((center.z - (4.0 - 0.05) / (12.0 - 0.05)).abs() < 1e-5);
    }
}
