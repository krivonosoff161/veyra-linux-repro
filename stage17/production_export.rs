//! Temporary Stage 17 test injected only into an ephemeral exact-SHA Veyra export.
//!
//! It is not Veyra source and is never committed into upstream. It writes raw,
//! canonical production bytes solely to the runner directory named by
//! `VEYRA_STAGE17_EXPORT_DIR`; it emits neither bytes nor paths to stdout.

use ed25519_dalek::SigningKey;
use std::env;
use std::fs;
use std::path::PathBuf;
use vam_native::observer_synthesis::{
    canonical_discovery_request_v5_bytes, canonical_discovery_result_v5_bytes,
    synthesize_discovery_v5, DiscoverySearchRequestV5, ALL_DISCOVERY_BENCHMARKS_V5,
};
use vam_native::observer_worker::{
    build_autonomous_replay_package_v5, decode_autonomous_replay_package_v5,
    encode_autonomous_replay_package_v5, verify_autonomous_replay_package_v5, ManifestEntryV4,
    ManifestKindV4, ReplayTrustKeyV5, ReplayTrustPolicyV5, WorkerPolicyManifestV5,
    MAX_AUTONOMOUS_REPLAY_V5_BYTES,
};

const SOURCE_DIGEST: [u8; 32] = [
    0x24, 0x13, 0x0a, 0x49, 0x0a, 0x06, 0xa1, 0x10, 0x49, 0xe4, 0xe7, 0x90, 0xe7, 0xd9,
    0xc7, 0xc7, 0xdc, 0x33, 0xfe, 0xe2, 0xb6, 0x18, 0xc8, 0x1e, 0xd4, 0x38, 0x8c, 0xc8,
    0x8e, 0x88, 0x74, 0x6e,
];
const TOOLCHAIN_DECLARATION_DIGEST: [u8; 32] = [0x32; 32];

fn manifests() -> Vec<ManifestEntryV4> {
    vec![
        ManifestEntryV4 {
            kind: ManifestKindV4::Source,
            name: "vam/native/src/observer_synthesis/synthesis_v5.rs".to_owned(),
            digest: SOURCE_DIGEST,
        },
        ManifestEntryV4 {
            kind: ManifestKindV4::Toolchain,
            name: "rustc-1.95.0".to_owned(),
            digest: TOOLCHAIN_DECLARATION_DIGEST,
        },
    ]
}

fn policy() -> (Vec<SigningKey>, ReplayTrustPolicyV5) {
    let signing = vec![
        SigningKey::from_bytes(&[0x51; 32]),
        SigningKey::from_bytes(&[0x52; 32]),
    ];
    let trust = signing
        .iter()
        .map(|key| ReplayTrustKeyV5::new(key.verifying_key().to_bytes(), 4, 8).unwrap())
        .collect();
    (signing, ReplayTrustPolicyV5::new(6, 2, trust).unwrap())
}

fn export_dir() -> PathBuf {
    let value = env::var("VEYRA_STAGE17_EXPORT_DIR").expect("stage17 export path absent");
    let root = PathBuf::from(value);
    assert!(root.is_absolute(), "stage17 export path must be absolute");
    assert!(!root.exists(), "stage17 export path must be fresh");
    root
}

#[test]
fn export_all_five_canonical_production_cases() {
    let root = export_dir();
    fs::create_dir_all(&root).unwrap();
    let (signing, trust) = policy();

    for id in ALL_DISCOVERY_BENCHMARKS_V5 {
        let request = DiscoverySearchRequestV5::systematic(id);
        let result = synthesize_discovery_v5(&request).unwrap();
        let request_bytes = canonical_discovery_request_v5_bytes(&request).unwrap();
        let result_bytes = canonical_discovery_result_v5_bytes(&result).unwrap();
        assert!(request_bytes.len() <= 1_024);
        assert!(result_bytes.len() <= 8 * 1_024);
        let package = build_autonomous_replay_package_v5(
            &request,
            &result,
            manifests(),
            WorkerPolicyManifestV5::not_executed(),
            &signing,
        )
        .unwrap();
        assert_eq!(package.request_bytes(), request_bytes);
        assert_eq!(package.result_bytes(), result_bytes);
        let encoded = encode_autonomous_replay_package_v5(&package).unwrap();
        assert!(encoded.len() <= MAX_AUTONOMOUS_REPLAY_V5_BYTES);
        let decoded = decode_autonomous_replay_package_v5(&encoded).unwrap();
        assert_eq!(decoded.request_bytes(), request_bytes);
        assert_eq!(decoded.result_bytes(), result_bytes);
        assert_eq!(verify_autonomous_replay_package_v5(&decoded, &trust).unwrap(), result);

        let prefix = id.as_str();
        fs::write(root.join(format!("{prefix}.request.bin")), request_bytes).unwrap();
        fs::write(root.join(format!("{prefix}.result.bin")), result_bytes).unwrap();
        fs::write(root.join(format!("{prefix}.vor5.bin")), encoded).unwrap();
    }
    assert_eq!(fs::read_dir(&root).unwrap().count(), 15);
}
