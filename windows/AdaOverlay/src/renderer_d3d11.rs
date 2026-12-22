//! Native Direct3D 11 + DirectComposition Transparent 60 FPS Renderer.
//! Renders:
//! 1. Soft height-reactive ambient-occlusion contact shadow on Windows surfaces
//! 2. 45-bone hardware-skinned seamless Tripo3D Spirit Fox-Kitten with 3-tone anime cel shading,
//!    per-pixel Fresnel internal crease contours, dynamic near/far limb tinting & AN34 spirit glow
//! 3. Per-limb depth-tested inverted-hull anime ink shells (1.7 mm cool indigo)
//! 4. 4-point icy/warm spirit sparkles + complete Debug Mode (SOLID/PASS ledges, parkour walls,
//!    sensor rays, multi-hop route, target crosshair, paw dots, and live telemetry HUD card!)

#[cfg(windows)]
mod platform {
    use std::mem::size_of;
    use std::path::Path;

    use windows::Win32::Foundation::HWND;
    use windows::Win32::Graphics::Direct3D::Fxc::D3DCompile;
    use windows::Win32::Graphics::Direct3D::{
        ID3DBlob, D3D_DRIVER_TYPE_HARDWARE, D3D_DRIVER_TYPE_WARP, D3D_FEATURE_LEVEL_11_0,
        D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST,
    };
    use windows::Win32::Graphics::Direct3D11::{
        D3D11CreateDevice, ID3D11BlendState, ID3D11Buffer, ID3D11DepthStencilState,
        ID3D11DepthStencilView, ID3D11Device, ID3D11DeviceContext, ID3D11InputLayout,
        ID3D11PixelShader, ID3D11RasterizerState, ID3D11RenderTargetView, ID3D11SamplerState,
        ID3D11ShaderResourceView, ID3D11Texture2D, ID3D11VertexShader, D3D11_BIND_CONSTANT_BUFFER,
        D3D11_BIND_DEPTH_STENCIL, D3D11_BIND_INDEX_BUFFER, D3D11_BIND_RENDER_TARGET,
        D3D11_BIND_SHADER_RESOURCE, D3D11_BIND_VERTEX_BUFFER, D3D11_BLEND_DESC,
        D3D11_BLEND_INV_SRC_ALPHA, D3D11_BLEND_ONE, D3D11_BLEND_OP_ADD, D3D11_BUFFER_DESC,
        D3D11_CLEAR_DEPTH, D3D11_COLOR_WRITE_ENABLE_ALL, D3D11_COMPARISON_LESS_EQUAL,
        D3D11_CPU_ACCESS_WRITE, D3D11_CREATE_DEVICE_BGRA_SUPPORT, D3D11_CULL_FRONT,
        D3D11_CULL_NONE, D3D11_DEPTH_STENCIL_DESC, D3D11_DEPTH_WRITE_MASK_ALL,
        D3D11_DEPTH_WRITE_MASK_ZERO, D3D11_FILL_SOLID, D3D11_FILTER_MIN_MAG_MIP_LINEAR,
        D3D11_INPUT_ELEMENT_DESC, D3D11_INPUT_PER_VERTEX_DATA, D3D11_MAPPED_SUBRESOURCE,
        D3D11_MAP_WRITE_DISCARD, D3D11_RASTERIZER_DESC, D3D11_RENDER_TARGET_BLEND_DESC,
        D3D11_SAMPLER_DESC, D3D11_SDK_VERSION, D3D11_SUBRESOURCE_DATA, D3D11_TEXTURE2D_DESC,
        D3D11_TEXTURE_ADDRESS_CLAMP, D3D11_USAGE_DEFAULT, D3D11_USAGE_DYNAMIC,
        D3D11_USAGE_IMMUTABLE, D3D11_VIEWPORT,
    };
    use windows::Win32::Graphics::DirectComposition::{
        DCompositionCreateDevice, IDCompositionDevice, IDCompositionTarget, IDCompositionVisual,
    };
    use windows::Win32::Graphics::Dxgi::Common::{
        DXGI_ALPHA_MODE_PREMULTIPLIED, DXGI_FORMAT_B8G8R8A8_UNORM, DXGI_FORMAT_D24_UNORM_S8_UINT,
        DXGI_FORMAT_R16G16B16A16_UINT, DXGI_FORMAT_R32G32B32A32_FLOAT, DXGI_FORMAT_R32G32B32_FLOAT,
        DXGI_FORMAT_R32G32_FLOAT, DXGI_FORMAT_R32_UINT, DXGI_FORMAT_R8G8B8A8_UNORM,
        DXGI_SAMPLE_DESC,
    };
    use windows::Win32::Graphics::Dxgi::{
        IDXGIAdapter, IDXGIDevice, IDXGIFactory2, IDXGISwapChain1, DXGI_PRESENT,
        DXGI_SCALING_STRETCH, DXGI_SWAP_CHAIN_DESC1, DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL,
        DXGI_USAGE_RENDER_TARGET_OUTPUT,
    };
    use windows_core::{s, Interface};

    use crate::math3d::Mat4;
    use crate::protocol::{
        AdaPose, DesktopLedgePayload, DesktopWallPayload, TripoRigManifest,
    };
    use crate::rig_solver::{role_tint_and_emission, SolvedRigFrame, TripoRigSolver, MAX_BONES};

    const SHADER_SRC: &str = include_str!("shaders.hlsl");
    const MAX_OVERLAY_VERTS: usize = 32_768;

    #[repr(C)]
    #[derive(Clone, Copy)]
    struct SkinnedVertex {
        pos: [f32; 3],
        nrm: [f32; 3],
        uv: [f32; 2],
        jidx: [u16; 4],
        jw: [f32; 4],
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    struct OverlayVertex {
        pos: [f32; 2],
        uv: [f32; 2],
        color: [f32; 4],
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    struct FrameCB {
        view_proj: Mat4,
        model: Mat4,
        tint: [f32; 4],
        emission: [f32; 4],
    }

    #[repr(C)]
    #[derive(Clone, Copy)]
    struct BonesCB {
        bones: [Mat4; MAX_BONES],
    }

    struct GpuMeshPart {
        role: String,
        has_outline: bool,
        vb: ID3D11Buffer,
        ib: ID3D11Buffer,
        index_count: u32,
        srv: ID3D11ShaderResourceView,
    }

    #[derive(Clone)]
    struct Sparkle {
        x: f32,
        y: f32,
        vx: f32,
        vy: f32,
        life: f32,
        max_life: f32,
        size: f32,
        is_warm: bool,
    }

    pub struct AdaD3D11Renderer {
        device: ID3D11Device,
        ctx: ID3D11DeviceContext,
        swap_chain: IDXGISwapChain1,
        _dcomp_device: IDCompositionDevice,
        _dcomp_target: IDCompositionTarget,
        _dcomp_visual: IDCompositionVisual,

        msaa_count: u32,
        msaa_color: ID3D11Texture2D,
        rtv: ID3D11RenderTargetView,
        _depth_tex: ID3D11Texture2D,
        dsv: ID3D11DepthStencilView,

        vs_cel: ID3D11VertexShader,
        ps_cel: ID3D11PixelShader,
        vs_ink: ID3D11VertexShader,
        ps_ink: ID3D11PixelShader,
        skinned_layout: ID3D11InputLayout,

        vs_overlay: ID3D11VertexShader,
        ps_overlay: ID3D11PixelShader,
        overlay_layout: ID3D11InputLayout,
        overlay_vb: ID3D11Buffer,

        frame_cb: ID3D11Buffer,
        bones_cb: ID3D11Buffer,
        sampler: ID3D11SamplerState,

        rs_double_sided: ID3D11RasterizerState,
        rs_cull_front: ID3D11RasterizerState,
        ds_enabled: ID3D11DepthStencilState,
        ds_disabled: ID3D11DepthStencilState,
        blend_opaque: ID3D11BlendState,
        blend_premul: ID3D11BlendState,

        width: u32,
        height: u32,

        parts: Vec<GpuMeshPart>,
        solver: Option<TripoRigSolver>,
        pub active_model_label: String,

        sparkles: Vec<Sparkle>,
        last_land_val: f64,
        last_wall_kick: bool,
        rng_state: u64,
        last_solved: SolvedRigFrame,
        overlay_verts: Vec<OverlayVertex>,
    }

    impl AdaD3D11Renderer {
        pub fn new(
            hwnd: HWND,
            width: u32,
            height: u32,
            tripo_dir: &Path,
        ) -> windows_core::Result<Self> {
            let width = width.max(64);
            let height = height.max(64);

            // 1. Create D3D11 Device (Hardware -> WARP fallback)
            let feature_levels = [D3D_FEATURE_LEVEL_11_0];
            let mut device_opt: Option<ID3D11Device> = None;
            let mut ctx_opt: Option<ID3D11DeviceContext> = None;

            let mut hr = unsafe {
                D3D11CreateDevice(
                    None,
                    D3D_DRIVER_TYPE_HARDWARE,
                    Default::default(),
                    D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                    Some(&feature_levels),
                    D3D11_SDK_VERSION,
                    Some(&mut device_opt),
                    None,
                    Some(&mut ctx_opt),
                )
            };
            if hr.is_err() {
                hr = unsafe {
                    D3D11CreateDevice(
                        None,
                        D3D_DRIVER_TYPE_WARP,
                        Default::default(),
                        D3D11_CREATE_DEVICE_BGRA_SUPPORT,
                        Some(&feature_levels),
                        D3D11_SDK_VERSION,
                        Some(&mut device_opt),
                        None,
                        Some(&mut ctx_opt),
                    )
                };
            }
            hr?;
            let device = device_opt.unwrap();
            let ctx = ctx_opt.unwrap();

            // 2. Create Premultiplied-Alpha DirectComposition SwapChain
            let dxgi_device: IDXGIDevice = device.cast()?;
            let adapter: IDXGIAdapter = unsafe { dxgi_device.GetAdapter()? };
            let factory: IDXGIFactory2 = unsafe { adapter.GetParent()? };

            let sc_desc = DXGI_SWAP_CHAIN_DESC1 {
                Width: width,
                Height: height,
                Format: DXGI_FORMAT_B8G8R8A8_UNORM,
                Stereo: false.into(),
                SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
                BufferUsage: DXGI_USAGE_RENDER_TARGET_OUTPUT,
                BufferCount: 2,
                Scaling: DXGI_SCALING_STRETCH,
                SwapEffect: DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL,
                AlphaMode: DXGI_ALPHA_MODE_PREMULTIPLIED,
                Flags: 0,
            };
            let swap_chain =
                unsafe { factory.CreateSwapChainForComposition(&dxgi_device, &sc_desc, None)? };

            // 3. Bind SwapChain to HWND via DirectComposition
            let dcomp_device: IDCompositionDevice =
                unsafe { DCompositionCreateDevice(&dxgi_device)? };
            let dcomp_target = unsafe { dcomp_device.CreateTargetForHwnd(hwnd, true)? };
            let dcomp_visual = unsafe { dcomp_device.CreateVisual()? };
            unsafe {
                dcomp_visual.SetContent(&swap_chain)?;
                dcomp_target.SetRoot(&dcomp_visual)?;
                dcomp_device.Commit()?;
            }

            // 4. Offscreen 4x MSAA Color + Depth targets
            let msaa_count = Self::pick_msaa_count(&device);
            let (msaa_color, rtv, depth_tex, dsv) =
                Self::create_targets(&device, width, height, msaa_count)?;

            // 5. Compile HLSL Shaders
            let vs_cel_blob = compile_shader(SHADER_SRC, "vs_cel", "vs_5_0")?;
            let ps_cel_blob = compile_shader(SHADER_SRC, "ps_cel", "ps_5_0")?;
            let vs_ink_blob = compile_shader(SHADER_SRC, "vs_ink", "vs_5_0")?;
            let ps_ink_blob = compile_shader(SHADER_SRC, "ps_ink", "ps_5_0")?;
            let vs_ov_blob = compile_shader(SHADER_SRC, "vs_overlay", "vs_5_0")?;
            let ps_ov_blob = compile_shader(SHADER_SRC, "ps_overlay", "ps_5_0")?;

            let mut vs_cel = None;
            let mut ps_cel = None;
            let mut vs_ink = None;
            let mut ps_ink = None;
            let mut vs_overlay = None;
            let mut ps_overlay = None;
            unsafe {
                device.CreateVertexShader(blob_bytes(&vs_cel_blob), None, Some(&mut vs_cel))?;
                device.CreatePixelShader(blob_bytes(&ps_cel_blob), None, Some(&mut ps_cel))?;
                device.CreateVertexShader(blob_bytes(&vs_ink_blob), None, Some(&mut vs_ink))?;
                device.CreatePixelShader(blob_bytes(&ps_ink_blob), None, Some(&mut ps_ink))?;
                device.CreateVertexShader(blob_bytes(&vs_ov_blob), None, Some(&mut vs_overlay))?;
                device.CreatePixelShader(blob_bytes(&ps_ov_blob), None, Some(&mut ps_overlay))?;
            }
            let vs_cel = vs_cel.unwrap();
            let ps_cel = ps_cel.unwrap();
            let vs_ink = vs_ink.unwrap();
            let ps_ink = ps_ink.unwrap();
            let vs_overlay = vs_overlay.unwrap();
            let ps_overlay = ps_overlay.unwrap();

            // 6. Input Layouts
            let skinned_elems = [
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("POSITION"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32B32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 0,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("NORMAL"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32B32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 12,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("TEXCOORD"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 24,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("BLENDINDICES"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R16G16B16A16_UINT,
                    InputSlot: 0,
                    AlignedByteOffset: 32,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("BLENDWEIGHT"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32B32A32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 40,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
            ];
            let mut skinned_layout = None;
            unsafe {
                device.CreateInputLayout(
                    &skinned_elems,
                    blob_bytes(&vs_cel_blob),
                    Some(&mut skinned_layout),
                )?;
            }
            let skinned_layout = skinned_layout.unwrap();

            let overlay_elems = [
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("POSITION"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 0,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("TEXCOORD"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 8,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
                D3D11_INPUT_ELEMENT_DESC {
                    SemanticName: s!("COLOR"),
                    SemanticIndex: 0,
                    Format: DXGI_FORMAT_R32G32B32A32_FLOAT,
                    InputSlot: 0,
                    AlignedByteOffset: 16,
                    InputSlotClass: D3D11_INPUT_PER_VERTEX_DATA,
                    InstanceDataStepRate: 0,
                },
            ];
            let mut overlay_layout = None;
            unsafe {
                device.CreateInputLayout(
                    &overlay_elems,
                    blob_bytes(&vs_ov_blob),
                    Some(&mut overlay_layout),
                )?;
            }
            let overlay_layout = overlay_layout.unwrap();

            // 7. Constant Buffers & Dynamic Overlay Vertex Buffer
            let frame_cb = create_dynamic_cb(&device, size_of::<FrameCB>() as u32)?;
            let bones_cb = create_dynamic_cb(&device, size_of::<BonesCB>() as u32)?;
            let overlay_vb = {
                let desc = D3D11_BUFFER_DESC {
                    ByteWidth: (MAX_OVERLAY_VERTS * size_of::<OverlayVertex>()) as u32,
                    Usage: D3D11_USAGE_DYNAMIC,
                    BindFlags: D3D11_BIND_VERTEX_BUFFER.0 as u32,
                    CPUAccessFlags: D3D11_CPU_ACCESS_WRITE.0 as u32,
                    ..Default::default()
                };
                let mut buf = None;
                unsafe { device.CreateBuffer(&desc, None, Some(&mut buf))? };
                buf.unwrap()
            };

            // 8. Pipeline States
            let sampler = {
                let desc = D3D11_SAMPLER_DESC {
                    Filter: D3D11_FILTER_MIN_MAG_MIP_LINEAR,
                    AddressU: D3D11_TEXTURE_ADDRESS_CLAMP,
                    AddressV: D3D11_TEXTURE_ADDRESS_CLAMP,
                    AddressW: D3D11_TEXTURE_ADDRESS_CLAMP,
                    MaxLOD: f32::MAX,
                    ..Default::default()
                };
                let mut s = None;
                unsafe { device.CreateSamplerState(&desc, Some(&mut s))? };
                s.unwrap()
            };

            let rs_double_sided = create_rasterizer(&device, D3D11_CULL_NONE)?;
            let rs_cull_front = create_rasterizer(&device, D3D11_CULL_FRONT)?;

            let ds_enabled = {
                let desc = D3D11_DEPTH_STENCIL_DESC {
                    DepthEnable: true.into(),
                    DepthWriteMask: D3D11_DEPTH_WRITE_MASK_ALL,
                    DepthFunc: D3D11_COMPARISON_LESS_EQUAL,
                    ..Default::default()
                };
                let mut s = None;
                unsafe { device.CreateDepthStencilState(&desc, Some(&mut s))? };
                s.unwrap()
            };

            let ds_disabled = {
                let desc = D3D11_DEPTH_STENCIL_DESC {
                    DepthEnable: false.into(),
                    DepthWriteMask: D3D11_DEPTH_WRITE_MASK_ZERO,
                    DepthFunc: D3D11_COMPARISON_LESS_EQUAL,
                    ..Default::default()
                };
                let mut s = None;
                unsafe { device.CreateDepthStencilState(&desc, Some(&mut s))? };
                s.unwrap()
            };

            let blend_opaque = {
                let mut desc = D3D11_BLEND_DESC::default();
                desc.RenderTarget[0] = D3D11_RENDER_TARGET_BLEND_DESC {
                    BlendEnable: false.into(),
                    RenderTargetWriteMask: D3D11_COLOR_WRITE_ENABLE_ALL.0 as u8,
                    ..Default::default()
                };
                let mut s = None;
                unsafe { device.CreateBlendState(&desc, Some(&mut s))? };
                s.unwrap()
            };

            let blend_premul = {
                let mut desc = D3D11_BLEND_DESC::default();
                desc.RenderTarget[0] = D3D11_RENDER_TARGET_BLEND_DESC {
                    BlendEnable: true.into(),
                    SrcBlend: D3D11_BLEND_ONE,
                    DestBlend: D3D11_BLEND_INV_SRC_ALPHA,
                    BlendOp: D3D11_BLEND_OP_ADD,
                    SrcBlendAlpha: D3D11_BLEND_ONE,
                    DestBlendAlpha: D3D11_BLEND_INV_SRC_ALPHA,
                    BlendOpAlpha: D3D11_BLEND_OP_ADD,
                    RenderTargetWriteMask: D3D11_COLOR_WRITE_ENABLE_ALL.0 as u8,
                };
                let mut s = None;
                unsafe { device.CreateBlendState(&desc, Some(&mut s))? };
                s.unwrap()
            };

            let mut renderer = Self {
                device,
                ctx,
                swap_chain,
                _dcomp_device: dcomp_device,
                _dcomp_target: dcomp_target,
                _dcomp_visual: dcomp_visual,
                msaa_count,
                msaa_color,
                rtv,
                _depth_tex: depth_tex,
                dsv,
                vs_cel,
                ps_cel,
                vs_ink,
                ps_ink,
                skinned_layout,
                vs_overlay,
                ps_overlay,
                overlay_layout,
                overlay_vb,
                frame_cb,
                bones_cb,
                sampler,
                rs_double_sided,
                rs_cull_front,
                ds_enabled,
                ds_disabled,
                blend_opaque,
                blend_premul,
                width,
                height,
                parts: Vec::new(),
                solver: None,
                active_model_label: "3D Cel (No Asset)".to_string(),
                sparkles: Vec::new(),
                last_land_val: 0.0,
                last_wall_kick: false,
                rng_state: 0x51A7_A4DA_1234_5678,
                last_solved: SolvedRigFrame::default(),
                overlay_verts: Vec::with_capacity(4096),
            };

            renderer.load_tripo_bundle(tripo_dir);
            Ok(renderer)
        }

        fn pick_msaa_count(device: &ID3D11Device) -> u32 {
            if let Ok(q) = unsafe { device.CheckMultisampleQualityLevels(DXGI_FORMAT_B8G8R8A8_UNORM, 4) } {
                if q > 0 {
                    return 4;
                }
            }
            1
        }

        fn create_targets(
            device: &ID3D11Device,
            width: u32,
            height: u32,
            msaa_count: u32,
        ) -> windows_core::Result<(
            ID3D11Texture2D,
            ID3D11RenderTargetView,
            ID3D11Texture2D,
            ID3D11DepthStencilView,
        )> {
            let color_desc = D3D11_TEXTURE2D_DESC {
                Width: width,
                Height: height,
                MipLevels: 1,
                ArraySize: 1,
                Format: DXGI_FORMAT_B8G8R8A8_UNORM,
                SampleDesc: DXGI_SAMPLE_DESC { Count: msaa_count, Quality: 0 },
                Usage: D3D11_USAGE_DEFAULT,
                BindFlags: D3D11_BIND_RENDER_TARGET.0 as u32,
                ..Default::default()
            };
            let mut color_tex = None;
            unsafe { device.CreateTexture2D(&color_desc, None, Some(&mut color_tex))? };
            let color_tex = color_tex.unwrap();

            let mut rtv = None;
            unsafe { device.CreateRenderTargetView(&color_tex, None, Some(&mut rtv))? };
            let rtv = rtv.unwrap();

            let depth_desc = D3D11_TEXTURE2D_DESC {
                Width: width,
                Height: height,
                MipLevels: 1,
                ArraySize: 1,
                Format: DXGI_FORMAT_D24_UNORM_S8_UINT,
                SampleDesc: DXGI_SAMPLE_DESC { Count: msaa_count, Quality: 0 },
                Usage: D3D11_USAGE_DEFAULT,
                BindFlags: D3D11_BIND_DEPTH_STENCIL.0 as u32,
                ..Default::default()
            };
            let mut depth_tex = None;
            unsafe { device.CreateTexture2D(&depth_desc, None, Some(&mut depth_tex))? };
            let depth_tex = depth_tex.unwrap();

            let mut dsv = None;
            unsafe { device.CreateDepthStencilView(&depth_tex, None, Some(&mut dsv))? };
            let dsv = dsv.unwrap();

            Ok((color_tex, rtv, depth_tex, dsv))
        }

        pub fn resize(&mut self, width: u32, height: u32) {
            let width = width.max(64);
            let height = height.max(64);
            if width == self.width && height == self.height {
                return;
            }
            unsafe {
                self.ctx.OMSetRenderTargets(None, None);
            }
            if unsafe {
                self.swap_chain
                    .ResizeBuffers(2, width, height, DXGI_FORMAT_B8G8R8A8_UNORM, Default::default())
            }
            .is_ok()
            {
                if let Ok((c, rtv, d, dsv)) =
                    Self::create_targets(&self.device, width, height, self.msaa_count)
                {
                    self.msaa_color = c;
                    self.rtv = rtv;
                    self._depth_tex = d;
                    self.dsv = dsv;
                    self.width = width;
                    self.height = height;
                    let _ = unsafe { self._dcomp_device.Commit() };
                }
            }
        }

        fn load_tripo_bundle(&mut self, dir: &Path) {
            let manifest_path = dir.join("rig_manifest.json");
            let Ok(raw) = std::fs::read_to_string(&manifest_path) else {
                return;
            };
            let Ok(manifest) = serde_json::from_str::<TripoRigManifest>(&raw) else {
                return;
            };
            if manifest.bones.is_empty() || manifest.parts.is_empty() {
                return;
            }

            let outline_roles = [
                "head", "ear_l", "ear_r", "chest_ruff", "torso", "leg_fl", "leg_fr", "leg_bl",
                "leg_br", "tail",
            ];

            let mut parts = Vec::with_capacity(manifest.parts.len());

            for part in &manifest.parts {
                let stem = &part.stem;
                let Ok(pos_b) = std::fs::read(dir.join(format!("{stem}_pos.bin"))) else { continue };
                let Ok(nrm_b) = std::fs::read(dir.join(format!("{stem}_nrm.bin"))) else { continue };
                let Ok(uv_b) = std::fs::read(dir.join(format!("{stem}_uv.bin"))) else { continue };
                let Ok(idx_b) = std::fs::read(dir.join(format!("{stem}_idx.bin"))) else { continue };
                let Ok(jidx_b) = std::fs::read(dir.join(format!("{stem}_jidx.bin"))) else { continue };
                let Ok(jw_b) = std::fs::read(dir.join(format!("{stem}_jw.bin"))) else { continue };

                let nv = part.vertex_count;
                if pos_b.len() < nv * 12
                    || nrm_b.len() < nv * 12
                    || uv_b.len() < nv * 8
                    || jidx_b.len() < nv * 8
                    || jw_b.len() < nv * 16
                    || idx_b.len() < part.index_count * 4
                {
                    continue;
                }

                let mut verts = Vec::with_capacity(nv);
                for i in 0..nv {
                    let read_f32 = |buf: &[u8], off: usize| -> f32 {
                        f32::from_le_bytes([buf[off], buf[off + 1], buf[off + 2], buf[off + 3]])
                    };
                    let read_u16 = |buf: &[u8], off: usize| -> u16 {
                        u16::from_le_bytes([buf[off], buf[off + 1]])
                    };
                    let p3 = i * 12;
                    let p2 = i * 8;
                    let p4 = i * 16;
                    verts.push(SkinnedVertex {
                        pos: [read_f32(&pos_b, p3), read_f32(&pos_b, p3 + 4), read_f32(&pos_b, p3 + 8)],
                        nrm: [read_f32(&nrm_b, p3), read_f32(&nrm_b, p3 + 4), read_f32(&nrm_b, p3 + 8)],
                        uv: [read_f32(&uv_b, p2), read_f32(&uv_b, p2 + 4)],
                        jidx: [
                            read_u16(&jidx_b, p2).min((MAX_BONES - 1) as u16),
                            read_u16(&jidx_b, p2 + 2).min((MAX_BONES - 1) as u16),
                            read_u16(&jidx_b, p2 + 4).min((MAX_BONES - 1) as u16),
                            read_u16(&jidx_b, p2 + 6).min((MAX_BONES - 1) as u16),
                        ],
                        jw: [
                            read_f32(&jw_b, p4),
                            read_f32(&jw_b, p4 + 4),
                            read_f32(&jw_b, p4 + 8),
                            read_f32(&jw_b, p4 + 12),
                        ],
                    });
                }

                let Ok(vb) = create_immutable_buffer(
                    &self.device,
                    verts.as_ptr() as *const core::ffi::c_void,
                    (verts.len() * size_of::<SkinnedVertex>()) as u32,
                    D3D11_BIND_VERTEX_BUFFER.0 as u32,
                ) else {
                    continue;
                };
                let Ok(ib) = create_immutable_buffer(
                    &self.device,
                    idx_b.as_ptr() as *const core::ffi::c_void,
                    (part.index_count * 4) as u32,
                    D3D11_BIND_INDEX_BUFFER.0 as u32,
                ) else {
                    continue;
                };

                let srv = create_texture_srv(&self.device, &dir.join(&part.tex))
                    .unwrap_or_else(|_| create_white_srv(&self.device).unwrap());

                parts.push(GpuMeshPart {
                    has_outline: outline_roles.contains(&part.role.as_str()),
                    role: part.role.clone(),
                    vb,
                    ib,
                    index_count: part.index_count as u32,
                    srv,
                });
            }

            if !parts.is_empty() {
                self.parts = parts;
                self.solver = Some(TripoRigSolver::from_manifest(&manifest));
                self.active_model_label = "Tripo3D 45-Bone Seamless (D3D11)".to_string();
            }
        }

        pub fn hit_rect(&self) -> (f32, f32, f32) {
            (
                self.last_solved.hit_center_x,
                self.last_solved.hit_center_y,
                self.last_solved.hit_radius,
            )
        }

        pub fn spawn_tap_sparkles(&mut self) {
            let (cx, cy, _) = self.hit_rect();
            self.spawn_sparkles(cx, cy + 16.0, 4, true);
        }

        pub fn on_new_pose(&mut self, pose: &AdaPose) {
            let impact = pose.land_impact.unwrap_or(0.0);
            if impact > 0.28 && self.last_land_val <= 0.28 {
                if let Some(fl) = pose.sites.get("paw_fl") {
                    if fl.len() >= 2 {
                        self.spawn_sparkles(
                            (fl[0] * pose.ppm) as f32,
                            (fl[1] * pose.ppm) as f32,
                            5,
                            false,
                        );
                    }
                }
            }
            self.last_land_val = impact;

            let wk = pose.wall_kick.unwrap_or(false);
            if wk && !self.last_wall_kick {
                if let Some(pel) = pose.sites.get("pelvis") {
                    if pel.len() >= 2 {
                        let side = pose.wall_kick_side.unwrap_or(0.0);
                        self.spawn_sparkles(
                            ((pel[0] + side * 0.06) * pose.ppm) as f32,
                            (pel[1] * pose.ppm) as f32,
                            7,
                            false,
                        );
                    }
                }
            }
            self.last_wall_kick = wk;

            if pose.expression == "happy" && self.rand_f32() < 0.14 {
                if let Some(h) = pose.sites.get("head") {
                    if h.len() >= 2 {
                        self.spawn_sparkles(
                            (h[0] * pose.ppm) as f32,
                            ((h[1] + 0.08) * pose.ppm) as f32,
                            1,
                            true,
                        );
                    }
                }
            }
        }

        fn rand_f32(&mut self) -> f32 {
            let mut x = self.rng_state;
            x ^= x >> 12;
            x ^= x << 25;
            x ^= x >> 27;
            self.rng_state = x;
            (((x.wrapping_mul(0x2545_F491_4F6C_DD1D)) >> 40) as f32) / ((1u32 << 24) as f32)
        }

        fn spawn_sparkles(&mut self, x: f32, y: f32, count: usize, warm: bool) {
            for _ in 0..count {
                let ang = 0.2 + self.rand_f32() * (std::f32::consts::PI - 0.4);
                let spd = 18.0 + self.rand_f32() * 36.0;
                let rx = (self.rand_f32() * 2.0 - 1.0) * 18.0;
                let ry = -4.0 + self.rand_f32() * 14.0;
                let size = 3.5 + self.rand_f32() * 3.0;
                self.sparkles.push(Sparkle {
                    x: x + rx,
                    y: y + ry,
                    vx: ang.cos() * spd,
                    vy: ang.sin() * spd + if warm { 16.0 } else { 6.0 },
                    life: 0.45,
                    max_life: 0.45,
                    size,
                    is_warm: warm,
                });
            }
            if self.sparkles.len() > 24 {
                let excess = self.sparkles.len() - 24;
                self.sparkles.drain(..excess);
            }
        }

        pub fn render_frame(
            &mut self,
            dt: f32,
            logical_w: f32,
            logical_h: f32,
            pose: Option<&AdaPose>,
            show_debug: bool,
            debug_ledges: &[DesktopLedgePayload],
            debug_walls: &[DesktopWallPayload],
        ) {
            // Advance sparkles
            for sp in &mut self.sparkles {
                sp.x += sp.vx * dt;
                sp.y += sp.vy * dt;
                sp.vy -= 35.0 * dt;
                sp.life -= dt;
            }
            self.sparkles.retain(|s| s.life > 0.0);

            let viewport = D3D11_VIEWPORT {
                TopLeftX: 0.0,
                TopLeftY: 0.0,
                Width: self.width as f32,
                Height: self.height as f32,
                MinDepth: 0.0,
                MaxDepth: 1.0,
            };

            unsafe {
                self.ctx.OMSetRenderTargets(Some(&[Some(self.rtv.clone())]), &self.dsv);
                self.ctx.RSSetViewports(Some(&[viewport]));
                self.ctx.ClearRenderTargetView(&self.rtv, &[0.0, 0.0, 0.0, 0.0]);
                self.ctx.ClearDepthStencilView(&self.dsv, D3D11_CLEAR_DEPTH.0 as u32, 1.0, 0);
                self.ctx.IASetPrimitiveTopology(D3D_PRIMITIVE_TOPOLOGY_TRIANGLELIST);
            }

            let ppm = pose.map(|p| p.ppm as f32).unwrap_or(285.0);
            let screen_w_m = (logical_w / ppm).max(2.0);
            let screen_h_m = (logical_h / ppm).max(1.5);
            let view_proj = Mat4::ortho_rh_d3d(0.0, screen_w_m, 0.0, screen_h_m, 4.0, 0.05, 12.0);

            // Solve 45-bone rig if pose available
            let solved_opt = pose.and_then(|p| {
                self.solver.as_ref().map(|s| {
                    let solved = s.solve(p);
                    self.last_solved = solved.clone();
                    solved
                })
            });

            // --- PASS 1: Contact Shadow + Debug Back Layer (below character) ---
            self.overlay_verts.clear();
            if show_debug {
                self.push_debug_ledges_and_walls(logical_w, logical_h, pose, debug_ledges, debug_walls);
            }
            if let Some(ref solved) = solved_opt {
                if solved.shadow_visible {
                    let cx = solved.shadow_x * ppm;
                    let cy = solved.shadow_y * ppm;
                    let rx = 0.125 * ppm * solved.shadow_scale;
                    let ry = 0.031 * ppm * solved.shadow_scale;
                    self.push_soft_ellipse(
                        cx,
                        cy,
                        rx,
                        ry,
                        logical_w,
                        logical_h,
                        [0.07, 0.14, 0.26, 0.30 * solved.shadow_opacity],
                    );
                }
            }
            self.flush_overlay_batch();

            // --- PASS 2: 3D 45-Bone Skinned Spirit Fox-Kitten + Per-Limb Anime Ink ---
            if let Some(ref solved) = solved_opt {
                if !self.parts.is_empty() {
                    let bones_cb_data = BonesCB {
                        bones: solved.skin_matrices,
                    };
                    write_cb(&self.ctx, &self.bones_cb, &bones_cb_data);

                    let stride = size_of::<SkinnedVertex>() as u32;
                    let offset = 0u32;

                    unsafe {
                        self.ctx.IASetInputLayout(&self.skinned_layout);
                        self.ctx.OMSetDepthStencilState(&self.ds_enabled, 0);
                        self.ctx.OMSetBlendState(&self.blend_opaque, None, 0xFFFF_FFFF);
                        self.ctx.VSSetConstantBuffers(
                            0,
                            Some(&[Some(self.frame_cb.clone()), Some(self.bones_cb.clone())]),
                        );
                        self.ctx.PSSetConstantBuffers(0, Some(&[Some(self.frame_cb.clone())]));
                        self.ctx.PSSetSamplers(0, Some(&[Some(self.sampler.clone())]));
                    }

                    // 2a. Main Cel-Shaded Parts
                    unsafe {
                        self.ctx.RSSetState(&self.rs_double_sided);
                        self.ctx.VSSetShader(&self.vs_cel, None);
                        self.ctx.PSSetShader(&self.ps_cel, None);
                    }
                    for part in &self.parts {
                        let (tint, emission) = role_tint_and_emission(
                            &part.role,
                            solved.right_is_near,
                            solved.side_strength,
                            solved.spirit_glow,
                        );
                        let fcb = FrameCB {
                            view_proj,
                            model: solved.model_matrix,
                            tint,
                            emission,
                        };
                        write_cb(&self.ctx, &self.frame_cb, &fcb);

                        unsafe {
                            self.ctx.PSSetShaderResources(0, Some(&[Some(part.srv.clone())]));
                            self.ctx.IASetVertexBuffers(0, 1, Some(&Some(part.vb.clone())), Some(&stride), Some(&offset));
                            self.ctx.IASetIndexBuffer(&part.ib, DXGI_FORMAT_R32_UINT, 0);
                            self.ctx.DrawIndexed(part.index_count, 0, 0);
                        }
                    }

                    // 2b. Per-Limb Depth-Tested Inverted-Hull Anime Ink Shells (1.7mm)
                    unsafe {
                        self.ctx.RSSetState(&self.rs_cull_front);
                        self.ctx.VSSetShader(&self.vs_ink, None);
                        self.ctx.PSSetShader(&self.ps_ink, None);
                    }
                    let ink_cb = FrameCB {
                        view_proj,
                        model: solved.model_matrix,
                        tint: [1.0, 1.0, 1.0, 1.0],
                        emission: [0.0, 0.0, 0.0, 0.0017],
                    };
                    write_cb(&self.ctx, &self.frame_cb, &ink_cb);

                    for part in &self.parts {
                        if !part.has_outline {
                            continue;
                        }
                        unsafe {
                            self.ctx.IASetVertexBuffers(0, 1, Some(&Some(part.vb.clone())), Some(&stride), Some(&offset));
                            self.ctx.IASetIndexBuffer(&part.ib, DXGI_FORMAT_R32_UINT, 0);
                            self.ctx.DrawIndexed(part.index_count, 0, 0);
                        }
                    }
                }
            }

            // --- PASS 3: Foreground Sparkles + Debug HUD & Sensor Rays ---
            self.overlay_verts.clear();
            for sp in &self.sparkles.clone() {
                let alpha = (sp.life / sp.max_life).clamp(0.0, 1.0);
                let col = if sp.is_warm {
                    [1.0, 0.86, 0.56, 0.92 * alpha]
                } else {
                    [0.64, 0.96, 1.0, 0.92 * alpha]
                };
                self.push_star4(sp.x, sp.y, sp.size * (0.65 + 0.35 * alpha), logical_w, logical_h, col);
            }
            if show_debug {
                if let Some(p) = pose {
                    self.push_debug_hud(logical_w, logical_h, p);
                }
            }
            self.flush_overlay_batch();

            // --- RESOLVE MSAA TO SWAPCHAIN & PRESENT ---
            if let Ok(back_buf) = unsafe { self.swap_chain.GetBuffer::<ID3D11Texture2D>(0) } {
                unsafe {
                    if self.msaa_count > 1 {
                        self.ctx.ResolveSubresource(
                            &back_buf,
                            0,
                            &self.msaa_color,
                            0,
                            DXGI_FORMAT_B8G8R8A8_UNORM,
                        );
                    } else {
                        self.ctx.CopyResource(&back_buf, &self.msaa_color);
                    }
                    let _ = self.swap_chain.Present(0, DXGI_PRESENT(0));
                }
            }
        }

        // MARK: - 2D Overlay Geometry Helpers (Bottom-Left Logical Coordinates -> NDC)
        #[inline]
        fn to_ndc(x: f32, y: f32, lw: f32, lh: f32) -> [f32; 2] {
            [(x / lw) * 2.0 - 1.0, (y / lh) * 2.0 - 1.0]
        }

        fn push_tri(&mut self, a: [f32; 2], b: [f32; 2], c: [f32; 2], uv_a: [f32; 2], uv_b: [f32; 2], uv_c: [f32; 2], color: [f32; 4]) {
            if self.overlay_verts.len() + 3 > MAX_OVERLAY_VERTS {
                return;
            }
            self.overlay_verts.push(OverlayVertex { pos: a, uv: uv_a, color });
            self.overlay_verts.push(OverlayVertex { pos: b, uv: uv_b, color });
            self.overlay_verts.push(OverlayVertex { pos: c, uv: uv_c, color });
        }

        fn push_rect(&mut self, x: f32, y: f32, w: f32, h: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let p0 = Self::to_ndc(x, y, lw, lh);
            let p1 = Self::to_ndc(x + w, y, lw, lh);
            let p2 = Self::to_ndc(x + w, y + h, lw, lh);
            let p3 = Self::to_ndc(x, y + h, lw, lh);
            let solid = [10.0, 10.0];
            self.push_tri(p0, p1, p2, solid, solid, solid, color);
            self.push_tri(p0, p2, p3, solid, solid, solid, color);
        }

        fn push_soft_ellipse(&mut self, cx: f32, cy: f32, rx: f32, ry: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let p0 = Self::to_ndc(cx - rx, cy - ry, lw, lh);
            let p1 = Self::to_ndc(cx + rx, cy - ry, lw, lh);
            let p2 = Self::to_ndc(cx + rx, cy + ry, lw, lh);
            let p3 = Self::to_ndc(cx - rx, cy + ry, lw, lh);
            self.push_tri(p0, p1, p2, [-1.0, -1.0], [1.0, -1.0], [1.0, 1.0], color);
            self.push_tri(p0, p2, p3, [-1.0, -1.0], [1.0, 1.0], [-1.0, 1.0], color);
        }

        fn push_line(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, thickness: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let dx = x2 - x1;
            let dy = y2 - y1;
            let len = (dx * dx + dy * dy).sqrt();
            if len < 0.5 {
                return;
            }
            let nx = -dy / len * (thickness * 0.5);
            let ny = dx / len * (thickness * 0.5);
            let p0 = Self::to_ndc(x1 + nx, y1 + ny, lw, lh);
            let p1 = Self::to_ndc(x2 + nx, y2 + ny, lw, lh);
            let p2 = Self::to_ndc(x2 - nx, y2 - ny, lw, lh);
            let p3 = Self::to_ndc(x1 - nx, y1 - ny, lw, lh);
            let solid = [10.0, 10.0];
            self.push_tri(p0, p1, p2, solid, solid, solid, color);
            self.push_tri(p0, p2, p3, solid, solid, solid, color);
        }

        fn push_dashed_line(&mut self, x1: f32, y1: f32, x2: f32, y2: f32, thickness: f32, dash: f32, gap: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let dx = x2 - x1;
            let dy = y2 - y1;
            let len = (dx * dx + dy * dy).sqrt();
            if len < 1.0 {
                return;
            }
            let ux = dx / len;
            let uy = dy / len;
            let mut d = 0.0;
            while d < len {
                let d_end = (d + dash).min(len);
                self.push_line(x1 + ux * d, y1 + uy * d, x1 + ux * d_end, y1 + uy * d_end, thickness, lw, lh, color);
                d += dash + gap;
            }
        }

        fn push_star4(&mut self, cx: f32, cy: f32, r: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let ir = r * 0.28;
            let center = Self::to_ndc(cx, cy, lw, lh);
            let pts = [
                Self::to_ndc(cx, cy + r, lw, lh),
                Self::to_ndc(cx + ir, cy + ir, lw, lh),
                Self::to_ndc(cx + r, cy, lw, lh),
                Self::to_ndc(cx + ir, cy - ir, lw, lh),
                Self::to_ndc(cx, cy - r, lw, lh),
                Self::to_ndc(cx - ir, cy - ir, lw, lh),
                Self::to_ndc(cx - r, cy, lw, lh),
                Self::to_ndc(cx - ir, cy + ir, lw, lh),
            ];
            let solid = [10.0, 10.0];
            for i in 0..8 {
                self.push_tri(center, pts[i], pts[(i + 1) % 8], solid, solid, solid, color);
            }
        }

        fn push_diamond(&mut self, cx: f32, cy: f32, r: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let t = Self::to_ndc(cx, cy + r, lw, lh);
            let ri = Self::to_ndc(cx + r, cy, lw, lh);
            let b = Self::to_ndc(cx, cy - r, lw, lh);
            let le = Self::to_ndc(cx - r, cy, lw, lh);
            let solid = [10.0, 10.0];
            self.push_tri(t, ri, b, solid, solid, solid, color);
            self.push_tri(t, b, le, solid, solid, solid, color);
        }

        /// Crisp tiny 5x7 pixel bitmap text renderer for the Debug Mode HUD card!
        fn push_text(&mut self, text: &str, x: f32, y_top: f32, scale: f32, lw: f32, lh: f32, color: [f32; 4]) {
            let mut pen_x = x;
            for ch in text.chars() {
                let glyph = glyph_5x7(ch);
                for (row, &bits) in glyph.iter().enumerate() {
                    for col in 0..5 {
                        if (bits & (1 << (4 - col))) != 0 {
                            let px = pen_x + (col as f32) * scale;
                            let py = y_top - ((row + 1) as f32) * scale;
                            self.push_rect(px, py, scale, scale, lw, lh, color);
                        }
                    }
                }
                pen_x += 6.0 * scale;
            }
        }

        fn ledge_color(kind: &str) -> [f32; 3] {
            match kind {
                "dock" => [1.0, 0.85, 0.15],
                "ax_input" => [1.0, 0.35, 0.65],
                "ui_card" => [0.25, 0.90, 0.45],
                "ax_bar" => [0.35, 0.95, 0.82],
                "win_top" => [0.22, 0.86, 1.0],
                "widget" => [1.0, 0.62, 0.18],
                _ => [0.75, 0.48, 1.0],
            }
        }

        fn push_debug_ledges_and_walls(
            &mut self,
            lw: f32,
            lh: f32,
            pose: Option<&AdaPose>,
            raw_ledges: &[DesktopLedgePayload],
            raw_walls: &[DesktopWallPayload],
        ) {
            self.push_line(0.0, 2.0, lw, 2.0, 2.0, lw, lh, [1.0, 1.0, 1.0, 0.35]);

            if let Some(p) = pose {
                if let Some(ref dbg) = p.debug {
                    let ppm = p.ppm as f32;
                    let slab_h = 0.024 * ppm;
                    for l in &dbg.sim_ledges {
                        let x1 = (l.x1 as f32) * ppm;
                        let x2 = (l.x2 as f32) * ppm;
                        let y_top = (l.z as f32) * ppm;
                        let rgb = Self::ledge_color(&l.kind);
                        if l.solid {
                            self.push_rect(x1, y_top - slab_h, (x2 - x1).max(2.0), slab_h, lw, lh, [rgb[0], rgb[1], rgb[2], 0.28]);
                            self.push_line(x1, y_top, x2, y_top, 3.5, lw, lh, [rgb[0], rgb[1], rgb[2], 0.95]);
                        } else {
                            self.push_dashed_line(x1, y_top, x2, y_top, 2.0, 7.0, 5.0, lw, lh, [rgb[0], rgb[1], rgb[2], 0.65]);
                        }
                        self.push_line(x1, y_top - 6.0, x1, y_top + 4.0, 2.0, lw, lh, [rgb[0], rgb[1], rgb[2], 0.9]);
                        self.push_line(x2, y_top - 6.0, x2, y_top + 4.0, 2.0, lw, lh, [rgb[0], rgb[1], rgb[2], 0.9]);
                    }
                    if let Some(ref walls) = dbg.sim_walls {
                        for w in walls {
                            let wx = (w.x as f32) * ppm;
                            let wy1 = (w.z1 as f32) * ppm;
                            let wy2 = (w.z2 as f32) * ppm;
                            let col = if w.kind == "ui_divider" {
                                [1.0, 0.58, 0.16, 0.90]
                            } else {
                                [0.44, 0.48, 0.98, 0.90]
                            };
                            self.push_dashed_line(wx, wy1, wx, wy2, 2.6, 6.0, 4.0, lw, lh, col);
                        }
                    }
                    return;
                }
            }

            for l in raw_ledges {
                let rgb = Self::ledge_color(&l.kind);
                self.push_line(l.x as f32, l.y as f32, (l.x + l.w) as f32, l.y as f32, 2.5, lw, lh, [rgb[0], rgb[1], rgb[2], 0.75]);
            }
            for w in raw_walls {
                let col = if w.kind == "ui_divider" {
                    [1.0, 0.58, 0.16, 0.75]
                } else {
                    [0.44, 0.48, 0.98, 0.75]
                };
                self.push_line(w.x as f32, w.y1 as f32, w.x as f32, w.y2 as f32, 2.2, lw, lh, col);
            }
        }

        fn push_debug_hud(&mut self, lw: f32, lh: f32, pose: &AdaPose) {
            let Some(ref dbg) = pose.debug else { return };
            let ppm = pose.ppm as f32;
            let ada_x = (dbg.px as f32) * ppm;
            let ada_y = (dbg.pz as f32) * ppm;
            let paw_ref_y = (dbg.min_paw_z as f32) * ppm;

            // Down scan rays (amber)
            for pt in &dbg.down_pts {
                if pt.len() == 2 {
                    let sx = (pt[0] as f32) * ppm;
                    let sy = (pt[1] as f32) * ppm;
                    self.push_line(sx, paw_ref_y, sx, sy, 1.4, lw, lh, [1.0, 0.85, 0.2, 0.65]);
                    self.push_diamond(sx, sy, 3.5, lw, lh, [1.0, 0.85, 0.2, 0.95]);
                }
            }
            // Up scan rays (cyan)
            for pt in &dbg.up_pts {
                if pt.len() == 2 {
                    let sx = (pt[0] as f32) * ppm;
                    let sy = (pt[1] as f32) * ppm;
                    self.push_line(sx, paw_ref_y, sx, sy, 1.4, lw, lh, [0.2, 0.9, 1.0, 0.75]);
                    self.push_diamond(sx, sy, 4.0, lw, lh, [0.2, 0.9, 1.0, 0.95]);
                }
            }
            // Nearest corner diamonds
            for pt in &dbg.corner_pts {
                if pt.len() == 2 {
                    self.push_diamond((pt[0] as f32) * ppm, (pt[1] as f32) * ppm, 5.0, lw, lh, [0.2, 0.95, 0.85, 0.9]);
                }
            }
            // Parkour plan polyline
            if let Some(ref plan) = dbg.plan_pts {
                let mut px0 = ada_x;
                let mut py0 = ada_y;
                for pt in plan {
                    if pt.len() == 2 {
                        let px1 = (pt[0] as f32) * ppm;
                        let py1 = (pt[1] as f32) * ppm;
                        self.push_dashed_line(px0, py0, px1, py1, 2.0, 6.0, 4.0, lw, lh, [0.25, 0.95, 0.45, 0.85]);
                        self.push_diamond(px1, py1, 4.5, lw, lh, [0.25, 0.95, 0.45, 1.0]);
                        px0 = px1;
                        py0 = py1;
                    }
                }
            }
            // Final target crosshair
            if dbg.final_target.len() == 2 {
                let fx = (dbg.final_target[0] as f32) * ppm;
                let fy = (dbg.final_target[1] as f32) * ppm;
                self.push_dashed_line(ada_x, ada_y, fx, fy, 1.6, 5.0, 4.0, lw, lh, [1.0, 0.35, 0.65, 0.78]);
                self.push_line(fx - 8.0, fy, fx + 8.0, fy, 2.0, lw, lh, [1.0, 0.35, 0.65, 0.95]);
                self.push_line(fx, fy - 8.0, fx, fy + 8.0, 2.0, lw, lh, [1.0, 0.35, 0.65, 0.95]);
            }
            // Immediate goal marker
            if dbg.goal.len() == 2 {
                self.push_diamond((dbg.goal[0] as f32) * ppm, (dbg.goal[1] as f32) * ppm, 7.0, lw, lh, [1.0, 0.9, 0.2, 0.95]);
            }
            // min_all_z red tick & paw contact dots
            let min_all_y = (dbg.min_all_z as f32) * ppm;
            self.push_line(ada_x - 28.0, min_all_y, ada_x + 28.0, min_all_y, 1.6, lw, lh, [1.0, 0.28, 0.28, 0.85]);
            let contacts = pose.contacts.as_deref().unwrap_or(&[false, false, false, false]);
            for (i, k) in ["paw_fl", "paw_fr", "paw_bl", "paw_br"].iter().enumerate() {
                if let Some(arr) = pose.sites.get(*k) {
                    if arr.len() >= 2 {
                        let hit = contacts.get(i).copied().unwrap_or(false);
                        let c = if hit { [0.2, 0.95, 0.4, 1.0] } else { [1.0, 0.25, 0.25, 1.0] };
                        self.push_diamond((arr[0] as f32) * ppm, (arr[1] as f32) * ppm, 4.0, lw, lh, c);
                    }
                }
            }

            // Live Telemetry HUD Card (top-right)
            let solid_n = dbg.sim_ledges.iter().filter(|l| l.solid).count();
            let pass_n = dbg.sim_ledges.len() - solid_n;
            let wall_n = dbg.sim_walls.as_ref().map(|w| w.len()).unwrap_or(0);
            let ver = dbg.version.as_deref().unwrap_or("v1.0.3-hardened");
            let sck_ok = dbg.sck_active.unwrap_or(false);
            let lines = [
                format!("ADA {} | WINDOWS D3D11 + DIRECTCOMP", ver),
                format!("VISUAL LEVELIZER: {}", if sck_ok { "ACTIVE (GDI+UIA+DWM)" } else { "DWM ONLY" }),
                format!("STATE: {} | POSE: {}", pose.state, dbg.skill_name),
                format!("MICRO: {} | VAULT:{} WALLKICK:{} DROP:{}",
                    pose.micro_anim.as_deref().unwrap_or("none"),
                    if pose.clamber.unwrap_or(false) { "Y" } else { "N" },
                    if pose.wall_kick.unwrap_or(false) { "Y" } else { "N" },
                    if dbg.drop_through { "Y" } else { "N" },
                ),
                format!("POS:({:.2},{:.2})M H:{:.2}M VEL:({:+.2},{:+.2})",
                    dbg.px, dbg.pz, pose.h_above.unwrap_or(0.0), dbg.vx, dbg.vz),
                format!("LEDGES:{} ({} SOLID / {} PASS) WALLS:{}",
                    dbg.sim_ledges.len(), solid_n, pass_n, wall_n),
                format!("DRIVES G:{:.2} S:{:.2} P:{:.2} A:{:.2}",
                    dbg.obs_min, dbg.obs_max, dbg.act_norm, dbg.act_max),
            ];

            let card_w = 510.0f32;
            let line_h = 16.0f32;
            let card_h = (lines.len() as f32) * line_h + 18.0;
            let cx = (lw - card_w - 18.0).max(12.0);
            let cy = (lh - card_h - 24.0).max(12.0);
            self.push_rect(cx, cy, card_w, card_h, lw, lh, [0.06, 0.08, 0.13, 0.86]);
            let border_col = if sck_ok { [0.22, 0.88, 1.0, 0.75] } else { [1.0, 0.62, 0.18, 0.75] };
            self.push_line(cx, cy, cx + card_w, cy, 1.5, lw, lh, border_col);
            self.push_line(cx, cy + card_h, cx + card_w, cy + card_h, 1.5, lw, lh, border_col);
            self.push_line(cx, cy, cx, cy + card_h, 1.5, lw, lh, border_col);
            self.push_line(cx + card_w, cy, cx + card_w, cy + card_h, 1.5, lw, lh, border_col);

            for (i, line) in lines.iter().enumerate() {
                let col = if i == 0 {
                    [0.48, 0.94, 1.0, 1.0]
                } else {
                    [0.92, 0.96, 1.0, 0.96]
                };
                self.push_text(line, cx + 10.0, cy + card_h - 10.0 - (i as f32) * line_h, 1.5, lw, lh, col);
            }
        }

        fn flush_overlay_batch(&self) {
            if self.overlay_verts.is_empty() {
                return;
            }
            let count = self.overlay_verts.len().min(MAX_OVERLAY_VERTS);
            unsafe {
                let mut mapped = D3D11_MAPPED_SUBRESOURCE::default();
                if self.ctx.Map(&self.overlay_vb, 0, D3D11_MAP_WRITE_DISCARD, 0, Some(&mut mapped)).is_ok() {
                    std::ptr::copy_nonoverlapping(
                        self.overlay_verts.as_ptr(),
                        mapped.pData as *mut OverlayVertex,
                        count,
                    );
                    self.ctx.Unmap(&self.overlay_vb, 0);
                }

                let stride = size_of::<OverlayVertex>() as u32;
                let offset = 0u32;
                self.ctx.IASetInputLayout(&self.overlay_layout);
                self.ctx.RSSetState(&self.rs_double_sided);
                self.ctx.OMSetDepthStencilState(&self.ds_disabled, 0);
                self.ctx.OMSetBlendState(&self.blend_premul, None, 0xFFFF_FFFF);
                self.ctx.VSSetShader(&self.vs_overlay, None);
                self.ctx.PSSetShader(&self.ps_overlay, None);
                self.ctx.IASetVertexBuffers(0, 1, Some(&Some(self.overlay_vb.clone())), Some(&stride), Some(&offset));
                self.ctx.Draw(count as u32, 0);
            }
        }
    }

    // MARK: - Low-level D3D11 Helpers
    fn compile_shader(src: &str, entry: &str, target: &str) -> windows_core::Result<ID3DBlob> {
        let entry_c = std::ffi::CString::new(entry).unwrap();
        let target_c = std::ffi::CString::new(target).unwrap();
        let mut code: Option<ID3DBlob> = None;
        let mut errs: Option<ID3DBlob> = None;
        unsafe {
            let res = D3DCompile(
                src.as_ptr() as *const core::ffi::c_void,
                src.len(),
                None,
                None,
                None,
                windows_core::PCSTR(entry_c.as_ptr() as *const u8),
                windows_core::PCSTR(target_c.as_ptr() as *const u8),
                0,
                0,
                &mut code,
                Some(&mut errs),
            );
            if let Err(e) = res {
                if let Some(err_blob) = errs {
                    let msg = String::from_utf8_lossy(blob_bytes(&err_blob));
                    eprintln!("HLSL compile error ({entry}): {msg}");
                }
                return Err(e);
            }
        }
        Ok(code.unwrap())
    }

    fn blob_bytes(blob: &ID3DBlob) -> &[u8] {
        unsafe {
            std::slice::from_raw_parts(blob.GetBufferPointer() as *const u8, blob.GetBufferSize())
        }
    }

    fn create_dynamic_cb(device: &ID3D11Device, byte_width: u32) -> windows_core::Result<ID3D11Buffer> {
        let aligned = (byte_width + 15) & !15;
        let desc = D3D11_BUFFER_DESC {
            ByteWidth: aligned,
            Usage: D3D11_USAGE_DYNAMIC,
            BindFlags: D3D11_BIND_CONSTANT_BUFFER.0 as u32,
            CPUAccessFlags: D3D11_CPU_ACCESS_WRITE.0 as u32,
            ..Default::default()
        };
        let mut buf = None;
        unsafe { device.CreateBuffer(&desc, None, Some(&mut buf))? };
        Ok(buf.unwrap())
    }

    fn write_cb<T: Copy>(ctx: &ID3D11DeviceContext, buf: &ID3D11Buffer, data: &T) {
        unsafe {
            let mut mapped = D3D11_MAPPED_SUBRESOURCE::default();
            if ctx.Map(buf, 0, D3D11_MAP_WRITE_DISCARD, 0, Some(&mut mapped)).is_ok() {
                std::ptr::copy_nonoverlapping(data as *const T, mapped.pData as *mut T, 1);
                ctx.Unmap(buf, 0);
            }
        }
    }

    fn create_immutable_buffer(
        device: &ID3D11Device,
        data: *const core::ffi::c_void,
        byte_width: u32,
        bind_flags: u32,
    ) -> windows_core::Result<ID3D11Buffer> {
        let desc = D3D11_BUFFER_DESC {
            ByteWidth: byte_width,
            Usage: D3D11_USAGE_IMMUTABLE,
            BindFlags: bind_flags,
            ..Default::default()
        };
        let init = D3D11_SUBRESOURCE_DATA {
            pSysMem: data,
            ..Default::default()
        };
        let mut buf = None;
        unsafe { device.CreateBuffer(&desc, Some(&init), Some(&mut buf))? };
        Ok(buf.unwrap())
    }

    fn create_rasterizer(
        device: &ID3D11Device,
        cull_mode: windows::Win32::Graphics::Direct3D11::D3D11_CULL_MODE,
    ) -> windows_core::Result<ID3D11RasterizerState> {
        let desc = D3D11_RASTERIZER_DESC {
            FillMode: D3D11_FILL_SOLID,
            CullMode: cull_mode,
            FrontCounterClockwise: true.into(), // Right-handed CCW matches glTF/SceneKit winding!
            DepthClipEnable: true.into(),
            MultisampleEnable: true.into(),
            ..Default::default()
        };
        let mut rs = None;
        unsafe { device.CreateRasterizerState(&desc, Some(&mut rs))? };
        Ok(rs.unwrap())
    }

    fn create_texture_srv(
        device: &ID3D11Device,
        path: &Path,
    ) -> windows_core::Result<ID3D11ShaderResourceView> {
        let img = image::open(path)
            .map_err(|_| windows_core::Error::empty())?
            .to_rgba8();
        let (w, h) = img.dimensions();
        let desc = D3D11_TEXTURE2D_DESC {
            Width: w,
            Height: h,
            MipLevels: 1,
            ArraySize: 1,
            Format: DXGI_FORMAT_R8G8B8A8_UNORM,
            SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
            Usage: D3D11_USAGE_IMMUTABLE,
            BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32,
            ..Default::default()
        };
        let init = D3D11_SUBRESOURCE_DATA {
            pSysMem: img.as_raw().as_ptr() as *const core::ffi::c_void,
            SysMemPitch: w * 4,
            SysMemSlicePitch: 0,
        };
        let mut tex = None;
        unsafe { device.CreateTexture2D(&desc, Some(&init), Some(&mut tex))? };
        let tex = tex.unwrap();
        let mut srv = None;
        unsafe { device.CreateShaderResourceView(&tex, None, Some(&mut srv))? };
        Ok(srv.unwrap())
    }

    fn create_white_srv(device: &ID3D11Device) -> windows_core::Result<ID3D11ShaderResourceView> {
        let px: [u8; 4] = [255, 255, 255, 255];
        let desc = D3D11_TEXTURE2D_DESC {
            Width: 1,
            Height: 1,
            MipLevels: 1,
            ArraySize: 1,
            Format: DXGI_FORMAT_R8G8B8A8_UNORM,
            SampleDesc: DXGI_SAMPLE_DESC { Count: 1, Quality: 0 },
            Usage: D3D11_USAGE_IMMUTABLE,
            BindFlags: D3D11_BIND_SHADER_RESOURCE.0 as u32,
            ..Default::default()
        };
        let init = D3D11_SUBRESOURCE_DATA {
            pSysMem: px.as_ptr() as *const core::ffi::c_void,
            SysMemPitch: 4,
            SysMemSlicePitch: 0,
        };
        let mut tex = None;
        unsafe { device.CreateTexture2D(&desc, Some(&init), Some(&mut tex))? };
        let tex = tex.unwrap();
        let mut srv = None;
        unsafe { device.CreateShaderResourceView(&tex, None, Some(&mut srv))? };
        Ok(srv.unwrap())
    }

    /// Minimal crisp 5x7 ASCII bitmap font for the Debug HUD card.
    fn glyph_5x7(ch: char) -> [u8; 7] {
        match ch.to_ascii_uppercase() {
            'A' => [0x0E, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
            'B' => [0x1E, 0x11, 0x11, 0x1E, 0x11, 0x11, 0x1E],
            'C' => [0x0E, 0x11, 0x10, 0x10, 0x10, 0x11, 0x0E],
            'D' => [0x1C, 0x12, 0x11, 0x11, 0x11, 0x12, 0x1C],
            'E' => [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x1F],
            'F' => [0x1F, 0x10, 0x10, 0x1E, 0x10, 0x10, 0x10],
            'G' => [0x0E, 0x11, 0x10, 0x17, 0x11, 0x11, 0x0F],
            'H' => [0x11, 0x11, 0x11, 0x1F, 0x11, 0x11, 0x11],
            'I' => [0x0E, 0x04, 0x04, 0x04, 0x04, 0x04, 0x0E],
            'J' => [0x07, 0x02, 0x02, 0x02, 0x12, 0x12, 0x0C],
            'K' => [0x11, 0x12, 0x14, 0x18, 0x14, 0x12, 0x11],
            'L' => [0x10, 0x10, 0x10, 0x10, 0x10, 0x10, 0x1F],
            'M' => [0x11, 0x1B, 0x15, 0x15, 0x11, 0x11, 0x11],
            'N' => [0x11, 0x19, 0x15, 0x13, 0x11, 0x11, 0x11],
            'O' => [0x0E, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
            'P' => [0x1E, 0x11, 0x11, 0x1E, 0x10, 0x10, 0x10],
            'Q' => [0x0E, 0x11, 0x11, 0x11, 0x15, 0x12, 0x0D],
            'R' => [0x1E, 0x11, 0x11, 0x1E, 0x14, 0x12, 0x11],
            'S' => [0x0F, 0x10, 0x10, 0x0E, 0x01, 0x01, 0x1E],
            'T' => [0x1F, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04],
            'U' => [0x11, 0x11, 0x11, 0x11, 0x11, 0x11, 0x0E],
            'V' => [0x11, 0x11, 0x11, 0x11, 0x11, 0x0A, 0x04],
            'W' => [0x11, 0x11, 0x11, 0x15, 0x15, 0x1B, 0x11],
            'X' => [0x11, 0x11, 0x0A, 0x04, 0x0A, 0x11, 0x11],
            'Y' => [0x11, 0x11, 0x0A, 0x04, 0x04, 0x04, 0x04],
            'Z' => [0x1F, 0x01, 0x02, 0x04, 0x08, 0x10, 0x1F],
            '0' => [0x0E, 0x11, 0x13, 0x15, 0x19, 0x11, 0x0E],
            '1' => [0x04, 0x0C, 0x04, 0x04, 0x04, 0x04, 0x0E],
            '2' => [0x0E, 0x11, 0x01, 0x06, 0x08, 0x10, 0x1F],
            '3' => [0x1E, 0x01, 0x01, 0x0E, 0x01, 0x01, 0x1E],
            '4' => [0x02, 0x06, 0x0A, 0x12, 0x1F, 0x02, 0x02],
            '5' => [0x1F, 0x10, 0x1E, 0x01, 0x01, 0x11, 0x0E],
            '6' => [0x06, 0x08, 0x10, 0x1E, 0x11, 0x11, 0x0E],
            '7' => [0x1F, 0x01, 0x02, 0x04, 0x08, 0x08, 0x08],
            '8' => [0x0E, 0x11, 0x11, 0x0E, 0x11, 0x11, 0x0E],
            '9' => [0x0E, 0x11, 0x11, 0x0F, 0x01, 0x02, 0x0C],
            ':' => [0x00, 0x04, 0x04, 0x00, 0x04, 0x04, 0x00],
            '.' => [0x00, 0x00, 0x00, 0x00, 0x00, 0x06, 0x06],
            ',' => [0x00, 0x00, 0x00, 0x00, 0x04, 0x04, 0x08],
            '-' => [0x00, 0x00, 0x00, 0x1F, 0x00, 0x00, 0x00],
            '+' => [0x00, 0x04, 0x04, 0x1F, 0x04, 0x04, 0x00],
            '/' => [0x01, 0x01, 0x02, 0x04, 0x08, 0x10, 0x10],
            '|' => [0x04, 0x04, 0x04, 0x04, 0x04, 0x04, 0x04],
            '(' => [0x02, 0x04, 0x08, 0x08, 0x08, 0x04, 0x02],
            ')' => [0x08, 0x04, 0x02, 0x02, 0x02, 0x04, 0x08],
            '_' => [0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1F],
            _ => [0x00; 7],
        }
    }
}

#[cfg(windows)]
pub use platform::AdaD3D11Renderer;
