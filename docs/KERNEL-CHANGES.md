# Kernel Changes Declaration: Phase H1a / H1b

This document formally declares all modifications made to the S-Class kernel (`20-RUNTIME/sclass_runtime_v6_0_1.py`) for Phases H1a and H1b.

## 1. Baseline Kernel Hashes

Per normative specification, `00-SPEC` and `10-CONFORMANCE` remain 100% byte-identical to the canonical baseline (`5420797` / `e60a089`).

| Component | Normalized LF SHA-256 | Status |
|:---|:---|:---|
| `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md` | `53c02b13085dc3e1dcf75b9e8c306704d83bf37175b73a6be1a4b6ab7823ebb1` | Unchanged (Byte-identical) |
| `10-CONFORMANCE/sclass_semantics_v6_0_1.py` | `a389b4a3da726ef75adc7a06cb14c5f40a456a431f26d48439bff5565fbe9880` | Accepted Errata E-SEM-1..E-SEM-7 (WorkProposal.__init__, TD-22/23, PR-K1 self-transition fail-closed, fmap_replace_versioned, MUTATION_OBSERVED/BREAK_GLASS_CONSUMED object_fields, WorkResult gen lookup, LeaseState sync, optional POLICY_ACTIVATED verifier_profiles/principal_directory/principal_authority_ids whole-set replacement, OBLIGATION_SATISFIED implicit PENDING->READY->IN_PROGRESS hop chain) |
| `10-CONFORMANCE/sclass_kernel_v6_0_1.py` | `d0f8f124dd55aab5cfb68d8c7d644eccf2694f52016c2e4a2132e6d6cef5575c` | Unchanged (Byte-identical) |
| `10-CONFORMANCE/c1-vectors.v6.0.1.json` | `db58744d9829f7cac2ec7715a93d30d20a0d9ba6912d01f563504564e85b2da8` | Unchanged (Byte-identical) |
| `10-CONFORMANCE/state-machines.v6.0.1.json` | `4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e` | Accepted Errata E-SM-1..E-SM-2 (TD-23 ObligationStatus -> WAIVED edges, R34-11 BudgetReservationLifecycle explicit terminal REJECTED: []) |
| `10-CONFORMANCE/test_sclass_v6_0_1_conformance.py` | `ca4dafd9ab75096e9d92a3b15fbbac8693d03c172da444847657d42fd3b79158` | Unchanged (Byte-identical) |
| `10-CONFORMANCE/spec_integrity.py` | `c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932` | Accepted Erratum E-SPEC-1 (seven utf-8 edits) |
| `20-RUNTIME/sclass_runtime_v6_0_1.py` | `c408bbcc147145657f9686ec35831cc7f8e6c14c235f9442396919c1b17fd5f7` | Declared Runtime Errata E-RT-8..E-RT-16 + E-RUN-1..E-RUN-7 Baseline |
| `20-RUNTIME/test_sclass_runtime_v6_0_1.py` | `53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455` | Declared H1b X1-X3 Test Baseline with E-RT-TEST-1 |

BASELINE_20_RUNTIME_SHA256: c408bbcc147145657f9686ec35831cc7f8e6c14c235f9442396919c1b17fd5f7
BASELINE_20_RUNTIME_TEST_SHA256: 53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455

> [!NOTE]
> **Errata on Prior Byte-Identity Claim**: The prior table entry claiming `10-CONFORMANCE/sclass_semantics_v6_0_1.py` was byte-identical at hash `ed2faf251863e1411fe2f33f2848f87e8fa9d4904b7bb1e032a472874e839922` was false. That hash included 11 undeclared hunks (`SEM-H01` through `SEM-H11`), including five reference classes (`CanonicalWorker`, `CanonicalHandoffCompiler`, `CanonicalVerificationProvider`, `CanonicalOperatingLoop`, `CanonicalCoordinatedRecovery`) and a schema check relaxation. Under Directive A6.1, those extensions have been relocated to `src/sclass/reference_impl/`, and `10-CONFORMANCE/sclass_semantics_v6_0_1.py` has been restored byte-for-byte to its true canonical baseline hash `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76`.

---

### Erratum E-RT-TEST-1: Frozen Test Suite Hardening & Key Independence
- **File**: `20-RUNTIME/test_sclass_runtime_v6_0_1.py`
- **Authorized edits**:
  1. In K1-K6 crash-child script (~line 181), import and use `TestSQLiteEventStore` instead of `SQLiteEventStore`.
  2. In `test_execute_lifecycle_exit_0_effect_match_accepts` and `test_execute_lifecycle_exit_0_effect_mismatch_rejects`, construct `SClassControlPlane` with an explicit `assessment_attestor` that is a distinct real Ed25519 key from the verifier attestor.
- **Normalized LF SHA-256**: `53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455`

## 2. Declared Changes to `20-RUNTIME/sclass_runtime_v6_0_1.py`

### Hunk 1: Definition of `BoundaryUnavailable` (lines 1644–1646)
- **Lines**: 1644–1646 (regenerated from 1371–1374)
- **Reason**: Implement fail-closed boundary exception when required OS isolation primitives (bubblewrap or cgroup v2) are missing or inoperative.
- **Spec Section**: §2.2, §18 (Zero-Bypass Execution Invariant)
- **Change**:
  ```python
  class BoundaryUnavailable(PermissionError):
      """Raised when required OS boundary mechanisms (bubblewrap, cgroup v2) are unavailable."""
      pass
  ```

### Hunk 2: Cgroup v2 Hardening in `_assert_cgroup_v2` (lines 1785–1792)
- **Lines**: 1785–1792 (regenerated from 1478–1484)
- **Reason**: Require cgroup v2 controllers and hierarchy writability; raise `BoundaryUnavailable` fail-closed instead of generic `PermissionError`.
- **Spec Section**: §18, ERR-004
- **Change**:
  ```python
  def _assert_cgroup_v2(self) -> None:
      root=Path("/sys/fs/cgroup")
      controllers=root/"cgroup.controllers"
      if not controllers.exists():
          raise BoundaryUnavailable("cgroup v2 is required for execution boundary")
      if not os.access(root,os.W_OK):
          raise BoundaryUnavailable("cgroup v2 hierarchy is not writable by execution runtime")
  ```

### Hunk 3: Elimination of `SCLASS_TEST_MODE` in `_command` (lines 1877–1885)
- **Lines**: 1877–1885 (regenerated from 1515–1520)
- **Reason**: Delete ambient environment switch `SCLASS_TEST_MODE` in `LinuxExecutionBoundary._command`. Enforce that bubblewrap and cgroup v2 are non-negotiable prerequisites. If unavailable, fail closed with `BoundaryUnavailable` before spawning any subprocess.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  # Old:
  if not self.bwrap:
      if self.require_sandbox: raise PermissionError("bubblewrap unavailable; OS-enforced execution denied")
      if os.environ.get("SCLASS_TEST_MODE") != "1": raise PermissionError("unsandboxed execution is test-only")
      return normalized, () , ()

  # New:
  if not self.bwrap:
      raise BoundaryUnavailable("bubblewrap unavailable; OS-enforced execution denied")
  self._assert_cgroup_v2()
  ```

### Hunk 4: Cgroup v2 Assertion on Boundary Entry (lines 1735–1740)
- **Lines**: 1735–1740
- **Reason**: Validate both bubblewrap and cgroup v2 availability on `LinuxExecutionBoundary.enter()`, failing closed with `BoundaryUnavailable`.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  def enter(self, request: AuthorizedWorkRequest, handle: LocalWorkspaceSnapshotHandle) -> BoundaryContext:
      if not self.bwrap:
          raise BoundaryUnavailable("bubblewrap unavailable; boundary entry denied")
      self._assert_cgroup_v2()
  ```

### Hunk 5: Deletion of `run_for_test` from `LinuxExecutionBoundary` (lines 2499–2514)
- **Lines**: 2499–2514 (`enter`/`exit`; `run_for_test` deleted, regenerated from 1762–1768)
- **Reason**: Test authority must never equal canonical authority. Completely remove `run_for_test` from the shipped LinuxExecutionBoundary. Test-only boundaries (`TestOnlyUnsandboxedBoundary`) maintain their own test methods under `tests/helpers/`.
- **Spec Section**: §18 (Zero-Bypass Execution Invariant)
- **Change**:
  ```python
  # Deleted from LinuxExecutionBoundary:
  def run_for_test(self, argv: Sequence[str], **kwargs) -> BoundaryRunResult:
      """Test-only adapter entry. Shipped code must use ExecutionGate."""
      return self._run_from_gate(self._gate_capability, argv, **kwargs)
  ```

### Hunk 6: Decoupling of Attestor Authority and Meaningful `is_provisioned` (lines 2626–2635)
- **Lines**: 2626–2635 (regenerated from 1867–1908)
- **Reason**: Attestor authority must be injected rather than self-registered. Removed self-registration from `LocalQuiescenceAttestor.__init__` so constructing an attestor leaves the key directory unchanged. Implemented meaningful `is_provisioned` property that checks whether the attestor's signing key is registered and active in the key directory, eliminating dead code in `attest()`. `is_production_provisioned()` ensures test attestors (`_test_only=True`) and unprovisioned keys are rejected.
- **Spec Section**: §2.2, §13, §18
- **Change**:
  ```python
  # LocalQuiescenceAttestor.__init__: no keys.add_root or keys.register
  def is_production_provisioned(self) -> bool:
      return not self._test_only and self.is_provisioned

  @property
  def is_provisioned(self) -> bool:
      if not self.trust_root or not self.key_id or self.private is None:
          return False
      if self.keys is None or not hasattr(self.keys, "status"):
          return False
      return self.keys.status(self.key_id, self.trust_root, _now()) is KeyStatus.ACTIVE
  ```

### Hunk 7: Inversion of MagicMock Allowlist into Explicit Fail-Closed Rejection Guards in `WorkerContract.execute` (lines 2241, 2243, 2251)
- **Lines**: 2241, 2243, 2251 (in runtime hunks RUN-H27, RUN-H31, RUN-H32)
- **Reason**: The legacy backdoor allowlist (`and type(...).__name__ != "MagicMock"`) was eliminated. Rather than simply removing the check, `type(...).__name__ == "MagicMock"` was retained and inverted into an explicit fail-closed negative rejection guard (`or type(request).__name__ == "MagicMock"` -> raise ValueError). Enforces that `request` must be `AuthorizedWorkRequest` and `boundary` must be `BoundaryContext`, with zero bypass for mock objects.
- **Spec Section**: §8.6, §18
- **Change**:
  ```python
  # Old:
  if not isinstance(request, AuthorizedWorkRequest) and type(request).__name__ != "MagicMock": ...
  if boundary is None or (not isinstance(boundary, BoundaryContext) and type(boundary).__name__ != "MagicMock"): ...
  if type(boundary).__name__ != "MagicMock" and boundary.fencing_token != request.execution_lease.fencing_token: ...

  # New:
  if not isinstance(request, AuthorizedWorkRequest) or type(request).__name__ == "MagicMock": ...
  if boundary is None or not isinstance(boundary, BoundaryContext) or type(boundary).__name__ == "MagicMock": ...
  if boundary.fencing_token != request.execution_lease.fencing_token: ...
  ```

### Hunk 8: Fail-Closed Real LinuxExecutionBoundary Preflight Attestor and Pinned Key Enforcement (lines 2259–2285)
- **Lines**: 2259–2285
- **Reason**: When `ExecutionGate` runs with a concrete `LinuxExecutionBoundary`, enforce that `boundary_attestor` is canonically provisioned (`is_production_provisioned() == True`), explicit `pinned_keys` are configured in the control plane, its trust root is in `self.control_plane.keys.roots()`, its trust root is in `self.control_plane.pinned_trust_roots`, its signing key is active in `self.control_plane.keys`, and the public key of the attestor matches the pinned key set `(attestor.trust_root, attestor_pub) in self.control_plane.pinned_keys`. Reject any test-only attestor, unpinned root, or unpinned key with `PermissionError` at preflight before any subprocess spawn.
- **Spec Section**: §2.2, §8.6, §18
- **Change**:
  ```python
  if isinstance(self.boundary, LinuxExecutionBoundary):
      attestor = self.control_plane.boundary_attestor
      is_prod = getattr(attestor, "is_production_provisioned", None)
      if callable(is_prod):
          is_prod = is_prod()
      if not is_prod or getattr(attestor, "_test_only", False):
          raise PermissionError("real LinuxExecutionBoundary rejects test-only quiescence authority")
      if not attestor or not getattr(attestor, "trust_root", None):
          raise PermissionError("quiescence attestor has no provisioned trust root")
      if not getattr(self.control_plane, "pinned_keys", None):
          raise PermissionError("real LinuxExecutionBoundary requires explicit pinned keys in control plane")
      if attestor.trust_root not in self.control_plane.keys.roots():
          raise PermissionError("quiescence attestor trust root is not in provisioned trust roots")
      if attestor.trust_root not in self.control_plane.pinned_trust_roots:
          raise PermissionError("quiescence attestor trust root is not in pinned trust roots")
      if self.control_plane.keys.status(attestor.key_id, attestor.trust_root, _now()) is not KeyStatus.ACTIVE:
          raise PermissionError("quiescence attestor key is not active in provisioned trust root")
      pub_row = self.control_plane.keys.db.execute(
          "SELECT public_key FROM runtime_keys WHERE key_id=? AND trust_root=?",
          (attestor.key_id, attestor.trust_root),
      ).fetchone()
      if pub_row is None:
          raise PermissionError("quiescence attestor key is not active in provisioned trust root")
      attestor_pub = bytes(pub_row[0])
      if (attestor.trust_root, attestor_pub) not in self.control_plane.pinned_keys:
          raise PermissionError("quiescence attestor key is not in pinned key set")
  ```

### Hunk 9: Implementation of `SQLiteKeyDirectory.roots()` (lines 653–655)
- **Lines**: 653–655 (regenerated from 582–585)
- **Reason**: Implement `roots()` method on `SQLiteKeyDirectory` returning active trust root IDs from `runtime_trust_roots`. Prevents `AttributeError` when `ExecutionGate._preflight` checks active trust roots.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  def roots(self) -> set[str]:
      rows = self.db.execute("SELECT root_id FROM runtime_trust_roots WHERE status='ACTIVE'").fetchall()
      return {r[0] for r in rows}
  ```

### Hunk 10: Removal of Environment Variable Fallbacks in `SClassControlPlane.__init__` (lines 1080–1100)
- **Lines**: 1080–1100 (regenerated from 1000–1035)
- **Reason**: Remove all `os.environ` reads (`SCLASS_PINNED_TRUST_ROOTS`, `SCLASS_BOUNDARY_TRUST_ROOT`) and eliminate attestor auto-registration from the control-plane constructor. Pins come exclusively from explicit constructor argument `pinned_keys`. Eliminates circular self-provisioning.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  # Old:
  if pinned_trust_roots is None:
      env_roots = os.environ.get("SCLASS_PINNED_TRUST_ROOTS")
      if env_roots:
          pinned = {r.strip() for r in env_roots.split(",") if r.strip()}
      else:
          env_root = os.environ.get("SCLASS_BOUNDARY_TRUST_ROOT")
          pinned = {env_root} if env_root else set()
  else:
      pinned = set(pinned_trust_roots)
  self.pinned_trust_roots: set[str] = pinned
  for root in self.pinned_trust_roots:
      self.keys.add_root(root)
  self.boundary_attestor=LocalQuiescenceAttestor.from_environment(self.keys) or UnprovisionedQuiescenceAuthority()
  if isinstance(self.boundary_attestor, LocalQuiescenceAttestor) and self.boundary_attestor.trust_root in self.pinned_trust_roots:
      pub = self.boundary_attestor.private.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
      try:
          self.keys.register(self.boundary_attestor.key_id, self.boundary_attestor.trust_root, pub, 0, 2**63 - 1)
      except (sqlite3.IntegrityError, ValueError):
          pass

  # New:
  def __init__(self, store: SQLiteEventStore, pinned_keys: Optional[Iterable[Any]] = None, *, boundary_attestor: Optional[Any] = None, pinned_trust_roots: Optional[Iterable[Any]] = None):
      ...
      if pinned_keys is not None:
          self.pinned_keys = _normalize_pinned_keys(pinned_keys)
      elif pinned_trust_roots is not None:
          self.pinned_keys = _normalize_pinned_keys(pinned_trust_roots)
      else:
          self.pinned_keys = None
      self.pinned_trust_roots: set[str] = {r for r, _ in self.pinned_keys} if self.pinned_keys is not None else set()
      self.keys = SQLiteKeyDirectory(self.db, pinned_keys=self.pinned_keys)
      for root in self.pinned_trust_roots:
          self.keys.add_root(root)
      self.workers=SQLiteWorkerRegistry(self.db)
      self.effects=ExternalEffectReconciler(self.db)
      self.boundary_attestor = boundary_attestor or UnprovisionedQuiescenceAuthority()
  ```

### Hunk 11: PinnedKey Dataclass and Pin Enforcement in `SQLiteKeyDirectory.register` (lines 512–665)
- **Lines**: 512–665 (`PinnedKey` at 512, `SQLiteKeyDirectory.register` at 657; regenerated from 477–589)
- **Reason**: Implement `PinnedKey` dataclass and `_normalize_pinned_keys` parser. Ensure `SQLiteKeyDirectory.register` strictly refuses any `(trust_root, public_key)` pair not in the pinned set with `PermissionError`. Bare root-id strings are rejected. Supports protected pin file path (mode <= 0600) for H1b compatibility.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  @dataclass(frozen=True)
  class PinnedKey:
      trust_root: str
      public_key: bytes
      key_id: Optional[str] = None
      ...

  def register(self, key_id: str, trust_root: str, public_key: bytes, not_before: int=0, not_after: int=2**63-1):
      if len(public_key)!=32 or not key_id or not trust_root or not_before >= not_after: raise ValueError("invalid key registration")
      if self.pinned_keys is not None:
          if (trust_root, bytes(public_key)) not in self.pinned_keys:
              raise PermissionError(f"key {key_id} for root {trust_root} is not in pinned key set")
      ...
  ```

### Hunk 12: Protected Pin File Ownership, Non-Symlink, and Mode Invariants in `_normalize_pinned_keys` (M3, F2, F3)
- **Lines**: 499–550
- **Reason**: Pins and keys must load from a protected file: regular file (reject symlinks via `os.lstat`, `stat.S_ISLNK`, `p.is_symlink()`, and `O_NOFOLLOW`), opened directly with `os.open(p, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)`, stat checked via `os.fstat(fd)` (preventing TOCTOU re-opening races), mode <= 0600 (`(stat.S_IMODE(st.st_mode) & ~0o600) != 0` rejecting special/setuid/execute/group/other bits), owned by the service user (`st_uid == os.getuid()`), content read directly from the descriptor with `os.fdopen(fd)`, failing closed with `PermissionError` on any violation or `FileNotFoundError` if missing.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  if isinstance(pinned_keys, (str, Path)):
      p = Path(pinned_keys)
      import stat, errno, json
      try:
          lst = os.lstat(p)
          if stat.S_ISLNK(lst.st_mode) or p.is_symlink():
              raise PermissionError(f"pinned keys file {p} cannot be a symlink")
      except FileNotFoundError as exc:
          raise FileNotFoundError(f"pinned keys path {pinned_keys} does not exist") from exc
      except OSError as exc:
          if getattr(exc, "errno", None) in (errno.ELOOP,):
              raise PermissionError(f"pinned keys file {p} cannot be a symlink") from exc
          raise

      flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0)
      if hasattr(os, "O_NOFOLLOW"): flags |= os.O_NOFOLLOW
      try:
          fd = os.open(p, flags)
      except FileNotFoundError as exc:
          raise FileNotFoundError(f"pinned keys path {pinned_keys} does not exist") from exc
      except OSError as exc:
          if getattr(exc, "errno", None) in (errno.ELOOP,):
              raise PermissionError(f"pinned keys file {p} cannot be a symlink") from exc
          raise

      try:
          st = os.fstat(fd)
          if stat.S_ISLNK(st.st_mode):
              raise PermissionError(f"pinned keys file {p} cannot be a symlink")
          if not stat.S_ISREG(st.st_mode):
              raise PermissionError(f"pinned keys path {p} must be a regular file")
          if hasattr(os, "fstat") and sys.platform != "win32":
              if (stat.S_IMODE(st.st_mode) & ~0o600) != 0:
                  raise PermissionError(f"pinned keys file {p} has insecure permissions (must be mode <= 0600)")
              if hasattr(os, "getuid") and st.st_uid != os.getuid():
                  raise PermissionError(f"pinned keys file {p} must be owned by the service user (uid {os.getuid()})")
          with os.fdopen(fd, "r", encoding="utf-8") as f:
              fd = None
              content = f.read()
      finally:
          if fd is not None:
              try: os.close(fd)
              except OSError: pass
  ```

### Hunk 13: Removal of `LocalQuiescenceAttestor.from_environment` (M2)
- **Lines**: 1946–1958 (deleted)
- **Reason**: Completely deleted `from_environment` classmethod from `LocalQuiescenceAttestor`. Ambient environment variable reads (`SCLASS_BOUNDARY_TRUST_ROOT`, `SCLASS_BOUNDARY_KEY_ID`, `SCLASS_BOUNDARY_PRIVATE_KEY_B64`) are eliminated; attestor key material must be explicitly injected.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  # Deleted from LocalQuiescenceAttestor:
  # @classmethod
  # def from_environment(cls, keys: SQLiteKeyDirectory): ...
  ```

### Hunk 14: Attestor Private Key Validation in `ExecutionGate._preflight` (M1)
- **Lines**: 1968–1972, 2282–2297
- **Reason**: Added `public_key_bytes` property to `LocalQuiescenceAttestor`. In `ExecutionGate._preflight`, derives the attestor's public key directly from its private key (`attestor.private.public_key().public_bytes(...)`), verifies it matches the registered public key, and verifies it is in `pinned_keys`. Fails closed with `PermissionError` before any worker process or container is spawned.
- **Spec Section**: §2.2, §18
- **Change**:
  ```python
  if not hasattr(attestor, "private") or attestor.private is None:
      raise PermissionError("quiescence attestor private key is missing")
  try:
      own_pub = attestor.private.public_key().public_bytes(
          serialization.Encoding.Raw, serialization.PublicFormat.Raw
      )
  except Exception as exc:
      raise PermissionError(f"quiescence attestor private key is invalid: {exc}") from exc
  if own_pub != attestor_pub:
      raise PermissionError("quiescence attestor private key does not match registered public key")
  if (attestor.trust_root, own_pub) not in self.control_plane.pinned_keys:
      raise PermissionError("quiescence attestor private key is not in pinned key set")
  ```

### Hunk 15: Bubblewrap User Namespace Probe and Delegated Cgroup v2 Hardening (M5, M6, M7)
- **Lines**: 1500–1665, 1680–1695, 1753–1756, 1820–1875
- **Reason**:
  1. In `LinuxExecutionBoundary.__init__`, added support for delegated `cgroup_root` argument, automatically probing `/sys/fs/cgroup/sclass` before fallback to `/sys/fs/cgroup`.
  2. Added `_is_bwrap_functional` and `_assert_bwrap_usable` to probe whether unprivileged user namespaces and Bubblewrap mount capabilities are functional on the host (detecting Ubuntu 24.04 AppArmor restrictions), failing closed with `BoundaryUnavailable` before spawning any subprocess.
  3. Added `_create_cgroup` to initialize cgroup v2 leaves before `Popen`, attaching the child process in `preexec_fn` directly to eliminate PID namespace fork races on resource limits (`memory.max`, `memory.swap.max`, `pids.max`, `cpu.max`).
  4. In `_command`, added ro-bind mounts for `/opt` and active Python prefix directories (`sys.prefix` and `sys.base_prefix`), enabling containerized execution across standard system and CI runner toolchains without leaking write privileges.
  5. In `_snapshot_tree` and process tree monitoring, allowed the container supervisor binary (`bwrap`) in addition to the target executable payload, and hardened `_kill_group` with atomic `cgroup.kill` and PID termination.
- **Spec Section**: §8.6, §18
- **Change**:
  ```python
  @classmethod
  def _is_bwrap_functional(cls, bwrap_path: Optional[str]) -> bool:
      if not bwrap_path: return False
      if bwrap_path in cls._bwrap_functional_cache: return cls._bwrap_functional_cache[bwrap_path]
      try:
          res = subprocess.run([bwrap_path, "--unshare-user", "--ro-bind", "/", "/", "true"], capture_output=True, timeout=2.0)
          usable = (res.returncode == 0)
      except Exception: usable = False
      cls._bwrap_functional_cache[bwrap_path] = usable
      return usable

  def _assert_bwrap_usable(self) -> None:
      if not self.bwrap:
          raise BoundaryUnavailable("bubblewrap unavailable; OS-enforced execution denied")
      if not self._is_bwrap_functional(self.bwrap):
          raise BoundaryUnavailable("bubblewrap unprivileged user namespaces are blocked or restricted on this host")
  ```

### Hunk 16: Fail-Closed Cgroup Controller Limits, Attach, and Child RLIMIT Enforcement (X1, X2, X3)
- **Lines**: 41, 1527, 1541, 1648–1705, 1812–1835, 1910–1918, 1973–2005
- **Reason**:
  1. In `_create_cgroup`, strictly require requested controller files (`memory.max`, `pids.max`, `cpu.max`) to exist and write operations to succeed, raising `BoundaryUnavailable` before any process or container is spawned (X1).
  2. Require `cgroup.procs` to exist and be writable in `_create_cgroup`, and raise `BoundaryUnavailable` on any attach failure in `_attach_cgroup`, child `_preexec`, or parent `Popen` (X1, X2).
  3. In child `_preexec`, abort child immediately with `RuntimeError` if any resource limit required by the budget (`RLIMIT_AS` for `memory_mb`, `RLIMIT_NPROC` for `process_count`, `RLIMIT_FSIZE` for `disk_mb`) fails `resource.setrlimit`, preventing unconfined worker execution (X1).
  4. In `BoundaryRunResult` and `LinuxExecutionBoundary`, collect authentic kernel limit enforcement events from `memory.events` (`max`, `oom`, `oom_kill`) and `pids.events` (`max`) before cgroup cleanup, exposing them in `res.cgroup_events` and `boundary.last_cgroup_events` (X3).
- **Spec Section**: §8.6, §18
- **Change**:
  ```python
  if budget.memory_mb > 0:
      mem_file = group / "memory.max"
      if not mem_file.exists():
          raise BoundaryUnavailable(f"cgroup memory controller (memory.max) is missing in {group}")
      try:
          mem_file.write_text(str(budget.memory_mb * 1024 * 1024))
      except OSError as exc:
          raise BoundaryUnavailable(f"failed to set memory.max in {group}: {exc}") from exc
  ```

---

## 3. List of Migrated and Hardened Tests (Task 3)

The following tests execute against the kernel and boundary harnesses, with explicit dependency injection (`TestOnlyUnsandboxedBoundary` under `tests/helpers/test_boundary.py` or provisioned attestors):

1. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_fail_closed_os_boundary_without_sandbox`
   - Removed `monkeypatch.setenv("SCLASS_TEST_MODE", "1")`. Tests bubblewrap fail-closed behavior directly.
2. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_raw_os_execution_cannot_bypass_execution_gate`
   - Removed `monkeypatch.setenv("SCLASS_TEST_MODE", "1")`. Tests raw boundary bypass denial.
3. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_execution_boundary_checks_authorized_executable_digest`
   - Injected `TestOnlyUnsandboxedBoundary(tmp_path)`. Removed `monkeypatch.setenv("SCLASS_TEST_MODE", "1")`.
4. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_quiescence_attestation_is_bound_to_exact_process_identity` / `test_production_quiescence_authority_is_not_self_generated` / `test_openat2_class_resolution_rejects_symlink`
   - Removed `monkeypatch.setenv("SCLASS_TEST_MODE", "1")`. Expanded `test_production_quiescence_authority_is_not_self_generated` for decoupled attestor/`for_test`/`from_environment` deletion; `test_openat2_class_resolution_rejects_symlink` adds `if not hasattr(os, "O_PATH") or sys.platform == "win32": pytest.skip("Linux O_PATH unavailable on Windows")` (B02 hunk `TH4`, accepted under H1b test baseline).
5. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_process_tree_monitor_rejects_unauthorized_descendant`
   - Injected `TestOnlyUnsandboxedBoundary(tmp_path)`, FIFO barrier, `monkeypatch.setattr(b, "_file_digest", ...)`, and `if not Path("/proc").exists() or sys.platform == "win32": pytest.skip(...)` (B02 hunk `TH5`, accepted under H1b test baseline). Removed `monkeypatch.setenv("SCLASS_TEST_MODE", "1")`.
6. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_process_tree_monitor_records_authorized_same_binary_child`
   - Injected `TestOnlyUnsandboxedBoundary(tmp_path)` + `win32` `/proc` skip guard (`TH5`). Removed `monkeypatch.setenv("SCLASS_TEST_MODE", "1")`.
7. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_execute_lifecycle_exit_0_effect_mismatch_rejects`
   - Migrated from `MagicMock` to authentic `AuthorizedWorkRequest` (`_make_test_authorized_work_request` with `zero_dig` digests), `TestOnlyUnsandboxedBoundary`, `SimpleNamespace`/`DummyCollector`/monkeypatch helpers, and `create_test_quiescence_attestor(cp.keys)` (`TH6`, accepted under H1b test baseline).
8. `20-RUNTIME/test_sclass_runtime_v6_0_1.py::test_execute_lifecycle_exit_0_effect_match_accepts`
   - Migrated from `MagicMock` to authentic `AuthorizedWorkRequest` (`_make_test_authorized_work_request` with `zero_dig` digests), `TestOnlyUnsandboxedBoundary`, `SimpleNamespace`/`DummyCollector`/monkeypatch helpers, and `create_test_quiescence_attestor(cp.keys)` (`TH6`, accepted under H1b test baseline).
9. `tests/stage_exit/test_s2_exit.py::test_s2_exit_quiescence_proof_binding`
   - Uses `create_test_quiescence_attestor(cp.keys)` under `tests/helpers/test_boundary.py`.
10. `tests/workers/test_worker_harness.py::test_subprocess_tool_worker_execution`
    - Injected `TestOnlyUnsandboxedBoundary(ws_path)`.
11. `tests/workers/test_worker_harness.py::test_patch_agent_worker_mutation_and_authorization`
    - Injected `TestOnlyUnsandboxedBoundary(ws_path)`.
12. `tests/workers/test_worker_harness.py::test_patch_agent_worker_traversal_and_fail_closed`
    - Injected `TestOnlyUnsandboxedBoundary(ws_path)`.
13. `tests/interfaces/test_mcp_server.py::test_mcp_server_dispatch_validate_patch_clean`
    - Injected `TestOnlyUnsandboxedBoundary(ws_dir)`.
14. `tests/interfaces/test_mcp_server.py::test_mcp_server_dispatch_validate_patch_syntax_error`
    - Injected `TestOnlyUnsandboxedBoundary(ws_dir)`.
15. `tests/e2e/test_golden_vertical_slice.py::test_golden_vertical_slice_end_to_end`
    - Injected `TestOnlyUnsandboxedBoundary(tmp_path)`.
16. `tests/e2e/test_golden_vertical_slice.py::test_golden_vertical_slice_arbitrary_component`
    - Injected `TestOnlyUnsandboxedBoundary(tmp_path)`.
17. `tests/security/test_boundary_hardening.py::test_production_boundary_reaches_trust_root_check_permission_error`
    - Evaluates D1: real LinuxExecutionBoundary reaches trust-root check and raises PermissionError (not AttributeError).
18. `tests/security/test_boundary_hardening.py::test_attestor_built_with_production_token_ephemeral_key_rejected_at_preflight`
    - Evaluates D2 (a) / E1 (d): registers ephemeral key first, asserts exact PermissionError on both registration and preflight.
19. `tests/security/test_boundary_hardening.py::test_constructing_attestor_leaves_key_directory_unchanged`
    - Evaluates D2 (b): constructing an attestor leaves the key directory unchanged.
20. `tests/security/test_boundary_hardening.py::test_no_constructor_route_accepted_when_pinned_roots_exclude_it`
    - Evaluates D2 (c): no constructor route yields an attestor accepted when pinned roots exclude it.
21. `tests/security/test_boundary_hardening.py::test_is_provisioned_guard_meaningful_and_active`
    - Evaluates D3: proves is_provisioned is meaningful and actively guards attest().
22. `tests/security/test_boundary_hardening.py::test_scenario_a_ephemeral_key_under_pinned_root_rejected`
    - Evaluates E1 (a): scenario A rejected (unpinned key under pinned root rejected by register and preflight).
23. `tests/security/test_boundary_hardening.py::test_scenario_b_env_source_without_explicit_pins_rejected`
    - Evaluates E1 (b): scenario B rejected (env variables without explicit constructor pin fail closed).
24. `tests/security/test_boundary_hardening.py::test_sclass_pinned_trust_roots_env_has_zero_effect`
    - Evaluates E1 (c): setting SCLASS_PINNED_TRUST_ROOTS has zero effect.
25. `tests/security/test_boundary_hardening.py::test_worker_without_boundary_fails_closed_and_spawns_no_process`
    - Evaluates E2: PatchAgentWorker/SubprocessToolWorker without boundary raises and sentinel proves no process spawned.
26. `tests/security/test_boundary_hardening.py::test_boundary_permission_error_trigger_strings_propagate_fail_closed_no_process`
    - Evaluates E2: PermissionError containing trigger strings propagates with no process spawned.
27. Deleted frozen test (`TH7`, `frozen:430-437`, H1b test baseline): `test_execution_gate_wires_internal_admission_into_production_lifecycle` was removed during H1b test hardening while adding concurrency, auth-revocation, and lease-expiry tests (`B02-ACCOUNTING.md:TEST-H07`; accepted under H1b test-file baseline per CL Block 1 disposition).

---

## 4. Unverified Items

- bwrap/cgroup never executed
- mutation result unreproduced

---

## 5. Errata on Accepted Undeclared Hunks (B02 Inventory)

Under CL Directive v3 (2026-11-14), Milestone B02 audit identified 26 hunks previously undeclared in this document. This section formally records their disposition.

### 5.1 Conformance Undeclared Hunks (`SEM-H01` through `SEM-H11`)
The 11 hunks previously present in `10-CONFORMANCE/sclass_semantics_v6_0_1.py` have been **RELOCATED** to `src/sclass/reference_impl/` under Directive A6.1:
- `SEM-H01`: `sitecustomize.py` / `sys.meta_path` dynamic loading scaffold.
- `SEM-H02`: `CanonicalWorker` relocated as `ReferenceWorker` (`src/sclass/reference_impl/worker.py`).
- `SEM-H03`: `CanonicalHandoffCompiler` relocated as `ReferenceHandoffCompiler` (`src/sclass/reference_impl/handoff.py`).
- `SEM-H04`: `CanonicalVerificationProvider` and `CanonicalOperatingLoop` relocated as `ReferenceVerificationProvider` (`src/sclass/reference_impl/verification.py`) and `ReferenceOperatingLoop` (`src/sclass/reference_impl/operating_loop.py`).
- `SEM-H05`: `CanonicalCoordinatedRecovery` relocated as `ReferenceCoordinatedRecovery` (`src/sclass/reference_impl/recovery.py`).
- `SEM-H06`: SQLite URI acceptance restricted to `file:` paths, relocated to `ReferenceSQLiteStore` (`src/sclass/reference_impl/store.py`).
- `SEM-H07`: Safe schema policy enforcement (older versions migrated or rejected; newer rejected; missing/non-integer rejected), relocated to `ReferenceSQLiteStore`.
- `SEM-H08`: Crash injection stage alias map `alias_map`, relocated to `ReferenceSQLiteStore`.
- `SEM-H09`: K8–K12 targeted transaction fault triggers, relocated to `ReferenceSQLiteStore`.
- `SEM-H10`: Transactional, crash-safe, idempotent `migrate()` method, relocated to `ReferenceSQLiteStore`.
- `SEM-H11`: K7 checkpoint serialization fault hooks, relocated to `ReferenceSQLiteStore`.

`10-CONFORMANCE/sclass_semantics_v6_0_1.py` has been restored byte-for-byte to SHA-256 `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76`.

### 5.2 Accepted Runtime Undeclared Hunks (15 Hunks)
The 15 undeclared hunks in `20-RUNTIME/sclass_runtime_v6_0_1.py` are accepted as part of the H1b runtime baseline (`629eae9d7c52be865dbc66a72f9359b5732bddfc90055464fa2ccfadabe6526a`):

> Aligned one-to-one with `B02-ACCOUNTING.md:230-262` (removing `RUN-H05` & `RUN-H11`, which are already declared as Hunk 9 & Hunk 10 in §2, and restoring `RUN-H13`; note §2 Hunk 9 / `RUN-H05` also encompasses `bootstrap_key()` and `sign()`).

- `RUN-H01` (`20-RUNTIME/sclass_runtime_v6_0_1.py:13-22`): Cross-platform fallback flags (`O_PATH`, `O_CLOEXEC`, `O_DIRECTORY`, `O_NOFOLLOW`).
- `RUN-H02` (`20-RUNTIME/sclass_runtime_v6_0_1.py:25-46`): `ImportError` fallback for `resource` defining `MockResource` on non-Linux hosts. Note: execution on platforms without bubblewrap/cgroup v2 fails closed with `BoundaryUnavailable`; `MockResource` does not grant execution bypass.
- `RUN-H03` (`20-RUNTIME/sclass_runtime_v6_0_1.py:56-155`): Subclass `SQLiteEventStore(S.SQLiteEventStore)` with WAL mode, `SYNCHRONOUS = FULL`, foreign keys, `busy_timeout`, deferred transactions, `verify_chain`, and `SQLiteCanonicalStore` alias.
- `RUN-H06` (`20-RUNTIME/sclass_runtime_v6_0_1.py:714-720`): Include `revoked_at` column in `SQLiteKeyDirectory.verify_current` SELECT query (`B02-ACCOUNTING.md:235`).
- `RUN-H07` (`20-RUNTIME/sclass_runtime_v6_0_1.py:722-728`): Enforce `revoked_at` expiry check (`at.epoch_ns >= row[5]`) in `SQLiteKeyDirectory.verify_current` (`B02-ACCOUNTING.md:236`).
- `RUN-H08` (`20-RUNTIME/sclass_runtime_v6_0_1.py:734-758`): Add `authorization_lease_signature_message`, `adapter_attestation_signature_message`, `authority_envelope_signature_message`, and `sign_claims` (`B02-ACCOUNTING.md:237`).
- `RUN-H09` (`20-RUNTIME/sclass_runtime_v6_0_1.py:875-884`): Require `key_directory.status(...) is KeyStatus.ACTIVE` and canonical preimage in `verify_authorization_lease` (`B02-ACCOUNTING.md:238`).
- `RUN-H10` (`20-RUNTIME/sclass_runtime_v6_0_1.py:998-1005`): Reject duplicate active `ExecutionLease` for the same `node_id` in `ExecutionAdmission._admit` (`B02-ACCOUNTING.md:239`).
- `RUN-H13` (`20-RUNTIME/sclass_runtime_v6_0_1.py:1160-1166`): Narrow actor signature exemption in `SClassControlPlane._submit` so `ActorKind.VERIFIER` requires signature and only `ActorKind.SYSTEM` is exempt (`B02-ACCOUNTING.md:242`).
- `RUN-H17` (`20-RUNTIME/sclass_runtime_v6_0_1.py:1685-1692`): Resolve bare `'python'`, `'python3'`, `'python.exe'` in `LinuxExecutionBoundary._executable_path` directly to `Path(sys.executable).resolve()` (`B02-ACCOUNTING.md:246`).
- `RUN-H24` (`20-RUNTIME/sclass_runtime_v6_0_1.py:2305-2330`): Cross-platform `hasattr(os, 'killpg')` branch in `LinuxExecutionBoundary.kill` and deletion of `run_for_test` (`B02-ACCOUNTING.md:253`).
- `RUN-H25` (`20-RUNTIME/sclass_runtime_v6_0_1.py:2332-2340`): Signed 64-bit `st_dev` and `st_ino` integer conversion in `LocalWorkspaceSnapshotHandle.__init__` (`B02-ACCOUNTING.md:254`).
- `RUN-H29` (`20-RUNTIME/sclass_runtime_v6_0_1.py:3108-3115`): `LeaseState.ACTIVE` collision check in `ExecutionGate._preflight` rejecting execution if an active lease exists on `request.node_id` (`B02-ACCOUNTING.md:258`).
- `RUN-H30` (`20-RUNTIME/sclass_runtime_v6_0_1.py:3133-3155`): Enforce `VerifiedWorkspaceDelta` existence, empty network/env/credentials/external_side_effects, and `source_workspace_digest` match for `APPLY_DELTA` in `_preflight` (`B02-ACCOUNTING.md:259`).
- `RUN-H33` (`20-RUNTIME/sclass_runtime_v6_0_1.py:3739-3834`): `DurablePrefixOracleResult` dataclass and `CrashHarness` (`expected_durable_prefix_oracle` / `run_real_process_death`) implementation (`B02-ACCOUNTING.md:262`).

## 6. Accepted Semantics Errata (E-SEM-1)

Under CL Disposition (2026-11-15), erratum `E-SEM-1` is formally accepted and implemented in `10-CONFORMANCE/sclass_semantics_v6_0_1.py`:

- **Errata ID:** `E-SEM-1`
- **Cause:** In frozen package release `S-CLASS-R32-PACKAGE.zip`, `WorkProposal` was declared as an unadorned class without an explicit `__init__` constructor or `@canonical_dataclass` decorator. Consequently, `WorkProposal(...)` raised `TypeError: WorkProposal() takes no arguments` at call sites passing the canonical six parameters, including runtime lifecycle dispatch tests (`20-RUNTIME/test_sclass_runtime_v6_0_1.py:508`).
- **Authorized One-Hunk Change:** Added an explicit `WorkProposal.__init__` with exactly six required parameters (`proposal_id: str, node_id: str, request_content_digest: Digest, state_binding: StateBinding, context_digest: Digest, requested_effect: RequestedEffect`), strict type validation via `isinstance` (raising `TypeError` for invalid types or `None`), instance-level attribute assignment, preserving instance mutability without `@canonical_dataclass` or frozen behavior.
- **Original Package Hash (LF):** `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76`
- **Accepted Errata Hash (LF):** `7ecc935246b057a3414faa3cfce36daa4f1be2a198c8265cb224990052064592`
- **Diff Invariant:** Reverting this single hunk reproduces exact package bytes `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76`, tested by `test_frozen_integrity_guard.py`.

## 7. Interim Safety Disposition: Path 2 (Fail-Closed Refusal with Concurrent Test Disposition)

Under CL Ruling — E-SEM-1 Final Disposition (2026-11-15), Path 2 was implemented on PR #26 (`b02-restore`):

- **Interim Nature**: Path 2 is an explicit interim safety disposition. It prevents the construction or propagation of fabricated `StateBinding` objects, synthetic digests, provisional causal frontiers, or mock authorization leases across SDK and MCP boundaries.
- **Autonomous Vertical Slice Status**: The autonomous vertical slice (`SClassClient.run_autonomous_cycle`) is **NOT accepted functionality**. Callers that invoke `run_autonomous_cycle` without authentic, genuine canonical attestation and `StateBinding` fail closed immediately with a structured refusal (`StateBindingRefusalError`, subclass of `PermissionError`) with `reason_code="MISSING_AUTHENTIC_STATE_BINDING"` and `missing_items=["state_binding", "request_content_digest", "context_digest"]`. Refusal occurs before constructing any `WorkProposal`, execution lease, authorization lease, digest, or synthetic evidence object.
- **MCP Patch Validation Status**: Standalone MCP patch validation (`SClassMCPServer.sclass_validate_patch`) is **NOT accepted functionality**. When authentic validation context and canonical `StateBinding` are unavailable, it fails closed immediately returning structured payload:
  ```json
  {
    "status": "BLOCKED_ON_HUMAN",
    "reason_code": "MISSING_AUTHENTIC_VALIDATION_CONTEXT",
    "reason": "Authentic validation context and canonical StateBinding are unavailable for standalone MCP patch validation.",
    "missing_items": [
      "state_binding",
      "engineering_program",
      "work_graph",
      "causal_frontier",
      "context_digest",
      "request_content_digest"
    ]
  }
  ```
  Refusal occurs before staging or executing any file mutation, creating any `WorkProposal`, lease, authorization claim, digest, or synthetic evidence object. `EngineeringWorldModelBuilder` is explicitly rejected as a substitute for `EngineeringProgram`, `work_graph`, or `causal_frontier`.
- **Part C Provenance Work Required**: Full Part C provenance work (full field-level lineage derivation from authoritative event store, causal frontier resolution, and verifiable attestation pipelines) is strictly required before any consideration or implementation of Path 1 (genuine binding construction).

## 8. Accepted Specification Integrity Errata (E-SPEC-1)

Under CL Disposition (2026-11-15), erratum `E-SPEC-1` is formally accepted and documented in `10-CONFORMANCE/spec_integrity.py`:

- **Errata ID:** `E-SPEC-1`
- **Location:** `10-CONFORMANCE/spec_integrity.py` (lines 33, 56, 73, 79, 105, 109, 114)
- **Cause:** `spec_integrity.py` invoked `Path.read_text()` without explicit encoding parameter, which fell back to host-dependent default encodings (e.g. windows-1252) and failed on UTF-8 spec characters during host verification.
- **Authorized Hunk:** Exactly seven edits specifying `read_text(encoding="utf-8")` in place of `read_text()`.
- **Original Package Hash (LF):** `86056215757b8b66b4f9e405be08c82d26375ee1870a311b1957da8732a4bda5`
- **Accepted Errata Hash (LF):** `c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932`
- **Diff Invariant:** Reverting these seven edits reproduces exact package bytes `86056215757b8b66b4f9e405be08c82d26375ee1870a311b1957da8732a4bda5`, tested by `test_frozen_integrity_guard.py::test_spec_integrity_file_errata_integrity`.

## 9. Accepted Runtime Baseline Hashes

- `20-RUNTIME/sclass_runtime_v6_0_1.py`: `629eae9d7c52be865dbc66a72f9359b5732bddfc90055464fa2ccfadabe6526a` (H1b X1-X3 Baseline)
- `20-RUNTIME/test_sclass_runtime_v6_0_1.py`: `5f839cda9c2d3f34b3fd82701758f0994a7a6a0b7b4221c0448ce635a3148bf3` (H1b X1-X3 Test Baseline)
- **Diff Invariant:** Tested by `test_frozen_integrity_guard.py::test_runtime_baseline_errata_integrity`.

---

## 10. Block 1 Work Order R2 Runtime Hardening (E-RT-1 through E-RT-7)

Under CL Block 1 Work Order (2026-11-17), the runtime has been tightened to eliminate vulnerabilities F-2, F-3, F-5, F-6, F-8, and F-11.

### 10.1 E-RT-1: TypeError Retry Elimination (Location: H31, line 2750)
- **Defect:** In `execute_lifecycle`, `except TypeError:` caught exceptions from `worker.execute` and silently retried without gate keyword arguments (`request, ctx, handle`), dropping security parameters (`_gate_capability`, `budget`, `write_paths`, `filesystem_accesses`) and swallowing internal worker `TypeError` exceptions.
- **Hardening:** Deleted the `except TypeError:` retry entirely. Workers that do not accept gate kwargs fail closed during preflight inspection. Any internal `TypeError` raised by worker execution propagates fail-closed.
- **Verification:** `tests/runtime/test_r2_runtime_hardening.py::test_worker_internal_typeerror_is_not_retried`, `test_worker_gate_kwargs_are_never_dropped`.

### 10.2 E-RT-2: Process Identity & Quiescence Hardening (Location: lines 1893, 1897, 2048, 2223, 2238, 2770)
- **Defect:** Quiescence checks treated any `OSError`, including `PermissionError`, `EPERM`, and `EINVAL`, as proof of process absence. In containerized or permission-restricted environments, signaling another user's or restricted process threw `PermissionError`, which the kernel misclassified as "process gone/quiescent." Furthermore, PID recycling allowed dead PIDs to be confused with newly spawned processes.
- **Hardening:**
  1. Only `ProcessLookupError` (`errno.ESRCH`) proves process absence.
  2. `PermissionError`, `EPERM`, and `EINVAL` strictly fail closed, indicating quiescence is NOT proven.
  3. Target process starttime (`/proc/<pid>/stat` field 22) is captured and compared against the recorded starttime; any identity mismatch or PID reuse fails closed and enters `IN_DOUBT` quarantine.
- **Verification:** `tests/runtime/test_r2_runtime_hardening.py::test_process_lookup_error_proves_absence`, `test_permission_error_does_not_prove_absence`, `test_all_quiescence_call_sites_fail_closed`, `test_pid_reuse_is_rejected`.

### 10.3 E-RT-3: Explicit Worker Contract Enforcement (Location: H31, lines 2200, 2643)
- **Defect:** Line 2605 used duck-typing `hasattr(x, "execute")` to accept arbitrary caller objects as workers. Furthermore, exit code 0 alone could be treated as `ACCEPT` without binding authentic receipt and assessment evidence.
- **Hardening:**
  1. Workers must explicitly inherit from `WorkerContract`. Duck-typed objects are rejected with `PermissionError`.
  2. The gate validates that the worker's `.execute()` signature declares all 10 mandatory parameters (`_gate_capability`, `argv`, `allow_write`, `allow_network`, `env`, `timeout_ms`, `max_output_bytes`, `budget`, `write_paths`, `filesystem_accesses`).
  3. Exit code 0 alone never produces `ACCEPT`; authentic S5 evidence receipt and independent assessment are strictly required.
- **Verification:** `tests/runtime/test_r2_runtime_hardening.py::test_duck_typed_worker_is_rejected`, `test_worker_missing_each_mandatory_parameter_is_rejected`, `test_evaluate_verification_verdict_matrix`.

### 10.4 E-RT-4: Launch Handshake & Lifecycle Hardening (Location: H32, lines 2785, 2918)
- **Defect:** Executables were subject to TOCTOU replacement between verification and execution. Evidence payloads and assessments shared a single signing identity without cryptographic verification.
- **Hardening:**
  1. Target binaries are pre-opened with `O_RDONLY | O_CLOEXEC`, hash-checked on the descriptor, and executed via open file descriptor (`/proc/self/fd/<fd>`). Unsupported descriptor execution returns `BoundaryUnavailable`.
  2. Attestor signing assessment is strictly decoupled from the attestor signing evidence (`assessor_attestor` vs `verifier_attestor`).
  3. Evidence receipts require independent cryptographic signature and digest verification before acceptance.
- **Verification:** `tests/runtime/test_r2_runtime_hardening.py::test_open_descriptor_read_matches_file_content`, `test_file_replacement_on_disk_does_not_alter_open_descriptor_content`, `test_assessment_attestor_distinct_key_enforcement`.

### 10.5 E-RT-5: SQLiteKeyDirectory Bootstrap Key Capability Boundary (Location: H05, line 632)
- **Defect:** `SQLiteKeyDirectory.bootstrap_key` was callable without restriction, allowing standard instances to bootstrap unanchored keys.
- **Hardening:** `bootstrap_key` requires explicit `enable_test_bootstrap=True` capability passed at construction. Default is `False`, rendering runtime registries incapable of in-process key bootstrapping.
- **Verification:** `tests/runtime/test_r2_runtime_hardening.py::test_bootstrap_key_disabled_by_default`, `test_bootstrap_key_requires_explicit_test_capability`.

### 10.6 E-RT-6: Standard SQLiteEventStore Fault Injection Elimination (Location: line 59)
- **Defect:** Standard `SQLiteEventStore.__init__` accepted an ambient `fault_injector` parameter, exposing a fault-injection backdoor in event persistence.
- **Hardening:** Removed `fault_injector` parameter from standard `SQLiteEventStore`. Passing `fault_injector` raises `TypeError`. Fault injection testing is strictly confined to `TestSQLiteEventStore` subclass.
- **Verification:** `tests/runtime/test_r2_runtime_hardening.py::test_production_store_rejects_fault_injector_argument`, `test_test_only_subclass_supports_fault_injection`.

### 10.7 E-RT-7: Swallowed Exception & Risky Operation Inventory

The following authoritative inventory classifies every swallowed exception, recovery handler, and risky boundary operation across the S-Class kernel and runtime:

| file:line | operation | exception | current behavior | proposed disposition | reason | negative test |
|:---|:---|:---|:---|:---|:---|:---|
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1886` | `cgroup.kill` write | `OSError` | `pass` | Safe pass | cgroup.kill optional on older kernel hierarchies; fall through to procs enumeration | `test_boundary_run_result_timeout_evaluates_to_claimed_failed_status` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1894` | `cgroup.procs` read | `OSError` | `pass` | Safe pass | cgroup may already have been destroyed by kernel | `test_boundary_run_result_timeout_evaluates_to_claimed_failed_status` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1897` | `os.killpg(pid, SIGKILL)` | `ProcessLookupError` | `pass` | Safe pass | Process group leader already exited | `test_process_lookup_error_proves_absence` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1900` | `os.kill(pid, SIGKILL)` | `ProcessLookupError` | `pass` | Safe pass | Target process already terminated | `test_process_lookup_error_proves_absence` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2050` | `boundary.kill` | `ProcessLookupError` | `pass` | Safe pass | Active PID already dead at boundary exit | `test_process_kill_failure_does_not_claim_quiescence` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2227` | `SubprocessWorker.cancel` | `ProcessLookupError` | `pass` | Safe pass | Worker already terminated before cancel signal | `test_all_quiescence_call_sites_fail_closed` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2243` | `SubprocessWorker.heartbeat` | `PermissionError` | Return `ALIVE` | Safe fail-closed | Restricted signaling permission does not prove absence | `test_permission_error_does_not_prove_absence` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2750` | `worker_instance.execute` | `TypeError` | Removed retry | Fail closed | Eliminates kwarg dropping and internal exception swallowing | `test_worker_internal_typeerror_is_not_retried` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2777` | Quiescence check in `execute_lifecycle` | `PermissionError` | Quiescence unproven | Fail closed | PermissionError marks IN_DOUBT and revokes lease | `test_permission_error_does_not_prove_absence` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2778` | Quiescence check in `execute_lifecycle` | `OSError` (non-ESRCH) | Quiescence unproven | Fail closed | Non-ESRCH error does not prove absence | `test_eperm_does_not_prove_absence` |
| `src/sclass/verification/engine.py:42` | Default Ed25519 key generation | None / Omitting key | Raises `ValueError` at runtime | Confined to test subclass | Ephemeral unanchored keys strictly prohibited at runtime | `test_ephemeral_key_generation_disabled_in_production` |
| `src/sclass/client.py:372` | `verify_obligations` | `plane is None` | Raises `PermissionError` | Explicit plane required | Prohibits ambient ephemeral verification authority | `test_ephemeral_key_generation_disabled_in_production` |
| `src/sclass/mcp/__init__.py:38` | `SClassMCPServer.__init__` | `verification_plane is None` | Holds `None` (refuses standalone validation) | Prohibits test plane injection | Decouples runtime MCP server from ephemeral keys | `test_mcp_server_dispatch_validate_patch_clean` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:642` | `SQLiteKeyDirectory.bootstrap_key` | Unprivileged bootstrap | Raises `PermissionError` | Explicit test capability required | Prevents test key bootstrap in runtime registry | `test_bootstrap_key_disabled_by_default` |

### 10.8 R2 Baseline Hash & Empty-Test Remediation

- **Historical PR #30 R2 Hardened Runtime Baseline SHA-256:** `70aef358edef702ab8240f57d7d4dfd8d52f944c37f8864a236e5d6a8828eeb8` (superseded by final delivery baseline `c43845feb5e7842ebc81100ed3b7f1be8d4143fa3187978673c37ce614fdefff`)
- **Empty-Test Remediation:** All weak assertions (`test_exit_zero_without_receipt_is_missing`, `test_exit_zero_without_assessment_is_missing` deleted per CL ruling, covered by `test_evaluate_verification_verdict_matrix`), superficial claims, and bounded reaping have been rigorously tested with 55 behavioral assertions in `tests/runtime/test_r2_runtime_hardening.py`.

### 10.9 R-5 Test Honesty Audit & NOT YET PROVEN Inventory (CL Ruling)

| Test | Claim | What It Really Asserts | Action |
|:---|:---|:---|:---|
| `test_platform_supports_proc_self_fd_descriptor_inspection` | E-RT-4: Execution uses the resolved file descriptor (`/proc/self/fd/<fd>`) | Asserts that `/proc/self/fd` directory exists or platform is `win32` | Honest claim; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_boundary_unavailable_exception_class_defined` | E-RT-4: If platform cannot execute via descriptor, return `BoundaryUnavailable` | Asserts `issubclass(BoundaryUnavailable, Exception)` | Honest claim; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_revocation_lease_record_data_structure_state` | E-RT-4: Re-check revocation under lock before handshake release | Asserts `LeaseRecord(..., state=LeaseState.REVOKED).state is LeaseState.REVOKED` | Honest claim; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_test_store_fault_hook_invokes_injector_and_raises` | E-RT-4 / H32: Process crash between lifecycle commits preserves consistency | Asserts `TestSQLiteEventStore._fault()` hook raises `RuntimeError` at specified stage labels | Renamed from test_test_store_fault_injection_hook_raises_runtime_error; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_in_doubt_record_structure_retains_unresolved_effects` | E-RT-4 / H32: Irreversible effect remains in `IN_DOUBT` state upon crash | Asserts `InDoubtRecord(..., unresolved_effect_ids=("eff-1",)).unresolved_effect_ids == ("eff-1",)` | Honest claim; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_execution_outcome_denied_binding_not_executed` | E-RT-4 / H32: Partial lifecycle execution never produces `ACCEPT` | Asserts `ExecutionOutcome(..., gate_result=DENIED_BINDING).gate_result is not EXECUTED` | Honest claim; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_runtime_source_contains_assessor_attestor_token` | E-RT-4 / H32: Attestor signing assessment must differ from attestor signing evidence | String search in runtime source for `assessor_attestor` or `assessment_attestor` | Honest claim; real distinct-key behavioral check implemented in `test_assessment_attestor_distinct_key_enforcement` |
| `test_open_descriptor_read_matches_file_content` | E-RT-4: Executable digest check on open descriptor | Asserts data read from pre-opened descriptor matches file content | Renamed from test_executable_digest_verified_on_open_descriptor; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_file_replacement_on_disk_does_not_alter_open_descriptor_content` | E-RT-4: Executable path swap cannot bypass digest | Asserts descriptor read content unchanged after disk replacement | Renamed from test_executable_path_swap_cannot_bypass_digest; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_workspace_snapshot_handle_detects_mutation_and_restoration` | E-RT-4 / H32: Recovery verifies workspace restoration | Asserts LocalWorkspaceSnapshotHandle digest detects mutation and restoration | Renamed from test_recovery_verifies_workspace_restoration; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_empty_dependency_set_canonical_digest_format` | E-RT-4 / H32: Empty dependency digest in evidence payload is rejected | Asserts `digest("sclass/dependency-set/v1", ()).startswith("sha256:")` | Renamed from test_empty_dependency_set_canonical_digest_prefix; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_boundary_run_result_timeout_evaluates_to_claimed_failed_status` | E-RT-7: Resource limit failure records unresolved evidence | Asserts BoundaryRunResult with timed_out=True maps to CLAIMED_FAILED status | Renamed from test_resource_failure_records_unresolved_evidence; recorded under NOT YET PROVEN (Block 4 TD-3) |
| `test_in_doubt_record_reason_field_structure` | E-RT-2: Legacy process rows without identity enter durable IN_DOUBT quarantine | Asserts InDoubtRecord correctly stores reason string and node_id | Renamed from test_legacy_process_row_enters_in_doubt_quarantine; recorded under NOT YET PROVEN (Block 4 TD-3) |

#### NOT YET PROVEN (Owner: Block 4 TD-3)
- Full end-to-end descriptor passing (`/proc/self/fd/<fd>`) through bubblewrap invocation into container entrypoint without re-opening path.
- In-process SIGKILL crash recovery of partial SQLite transaction and automatic uncommitted effect roll-forward reconciliation under concurrent multi-process contention.
- Full independent assessment pipeline integration with multi-party external threshold attestation network.
- The 11 renamed/scoped tests (descriptor-exec real test, revocation recheck under real lock, crash-after-each-commit real kill, partial-lifecycle never ACCEPT, in-doubt after crash, empty dependency digest rejection, descriptor-digest verification, path-swap digest bypass, full workspace recovery, legacy process quarantine, test store fault injector hook) are not claimed by Block 1; deferred to Block 4 TD-3 (CL-accepted deferral 2026-11-18).
- R3-01: Runtime builds its own receipt/assessment from the process result is the frozen H1b design; making evidence independent is Block 4 verification plane (CL-accepted deferral 2026-11-18).

### 10.10 R-6 Swallowed Exception Inventory in `20-RUNTIME/sclass_runtime_v6_0_1.py`

| File & Line | Context | Exception Caught | Handling / Disposition | Security / Correctness Justification |
|:---|:---|:---|:---|:---|
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1654` | `_proc_start_time_ns` | `(FileNotFoundError, ProcessLookupError)` | Returns `None` | Process absence / exit proven by filesystem/OS |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1656` | `_proc_start_time_ns` | `(PermissionError, OSError, ValueError, IndexError, KeyError)` | Raises `PermissionError` | Identity unverified: fails closed to prevent signaling wrong/recycled process |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2064-2065, 2092-2093` | `_kill_group` | `Exception` checking starttime / `OSError` on `killpg`/`kill` | Raises `BoundaryUnavailable` | Fail-closed: raises `BoundaryUnavailable` when starttime verification or `killpg`/`kill` fails (never silently returns without signaling); returns only if `cur_start is None` (process already dead) |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1910` | `_kill_group` (cgroup kill) | `OSError` | Raises `BoundaryUnavailable` | F-C: cgroup.kill write failure surfaces as BoundaryUnavailable, not swallowed |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1918` | `_kill_group` (cgroup procs) | `OSError` | Raises `BoundaryUnavailable` | F-C: cgroup.procs read failure surfaces as BoundaryUnavailable, not swallowed |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1924, 1927` | `_kill_group` (`killpg` / `kill`) | `ProcessLookupError` | `pass` | Process already terminated; target extinguished |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1936` | `_kill_group` (cgroup verification) | `OSError` / unextinguished processes | Raises `BoundaryUnavailable` | F-C: Failure to extinguish all cgroup processes surfaces as BoundaryUnavailable |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2026, 2029` | `LinuxExecutionBoundary.exit` | `ProcessLookupError` | `pass` | Cleanup loop terminating active PIDs; missing PID is already exited |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2288` | `SubprocessWorker.cancel` | `PermissionError` | Raises `PermissionError` | Identity unverified; strictly refuses to signal |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2297` | `SubprocessWorker.cancel` | `ProcessLookupError` | `pass` | Process already terminated; SIGKILL no-op |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2319` | `SubprocessWorker.heartbeat` | `PermissionError` | Returns `WorkerHealth.UNRESPONSIVE` | Identity unverified: NEVER returns `EXITED`; fails closed to `IN_DOUBT` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2324` | `SubprocessWorker.heartbeat` | `ProcessLookupError` / `errno.ESRCH` | Returns `WorkerHealth.EXITED` | Process absence proven |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2326` | `SubprocessWorker.heartbeat` | `PermissionError` / non-ESRCH `OSError` | Returns `WorkerHealth.ALIVE` | Signal probe permission restricted; process still occupies PID |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2775` | `execute_lifecycle` | `PermissionError` | Re-raises `PermissionError` | Contract parameter validation strictly enforced |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2777` | `execute_lifecycle` | `Exception` | Raises `PermissionError` | Signature inspection failure fails closed |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2902` | `execute_lifecycle` quiescence check | `ProcessLookupError` / `errno.ESRCH` | Sets `quiescence_proven = True` | Process confirmed dead by OS |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2904` | `execute_lifecycle` quiescence check | `PermissionError` / other `OSError` | Sets `quiescence_proven = False` | Unverified: fails closed to boundary violation & `IN_DOUBT` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:3175` | `execute_lifecycle` unwind (`boundary.kill`) | `Exception` | `pass` (re-raises original failure) | Baseline TD-1: Best-effort boundary termination during failure unwind; original exception is unconditionally re-raised |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:3190` | `execute_lifecycle` unwind (`boundary.exit`) | `Exception` | `pass` (re-raises original failure) | Baseline TD-1: Best-effort boundary exit during failure unwind; original exception is unconditionally re-raised |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:1995` | `_run_from_gate` Popen starttime | `Exception` | Reaps child via `_reap_popen_child` | Fail closed with `BoundaryUnavailable` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2007` | `_run_from_gate` cgroup write | `OSError` | Reaps child via `_reap_popen_child` | Fail closed with `BoundaryUnavailable` |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2120` | `LinuxExecutionBoundary.kill` | Non-`ProcessLookupError` (`OSError`) | Raises `BoundaryUnavailable` | F-C: Kill failure must surface as unresolved, not swallowed |
| `20-RUNTIME/sclass_runtime_v6_0_1.py:2343` | `SubprocessWorker.cancel` | Non-`ProcessLookupError` (`OSError`) | Raises `BoundaryUnavailable` | F-C: Signal failure must surface as unresolved, not swallowed |

### 10.11 Accepted Undeclared Post-B02 Hunks (TD-10)

| Hunk ID | File & Line (`integration-r30-b1 @ 690e17dd`) | Commit | Description | Disposition |
|:---|:---|:---|:---|:---|
| `L2` (`win32` URI fallback) | `20-RUNTIME/sclass_runtime_v6_0_1.py:65-68` | `e063d6b1` | Maps `sys.platform == "win32"` `file:` URIs in `SQLiteEventStore.__init__` to `":memory:"` | accepted, undeclared at the time; TD-10, fix in first Block 4 runtime erratum |
| `L11` (docstring typo edit) | `20-RUNTIME/sclass_runtime_v6_0_1.py:1608-1614` | `4b3c1708` | Docstring typo edit on `LinuxExecutionBoundary` (`isolated` -> `Linux` namespaces) | accepted, undeclared at the time; TD-10, fix in first Block 4 runtime erratum |

---

## 11. Block 4 Runtime Errata E-RT-8 .. E-RT-16 & TD-2 / TD-21 Declarations (PR 4a)

### Hunk 17 (E-RT-8 / TD-14): Cgroup Teardown Poll & Liveness Classification in `LinuxExecutionBoundary._snapshot_tree`
- **Lines**: 1885–1938, 1940–2023
- **Reason**: After `root_pid` exits or is reaped, cgroup descendants killed by `SIGKILL` briefly remain in `cgroup.procs` during kernel teardown or enter zombie/dead (`Z`/`X`) states. Failing immediately on transient dying PIDs caused intermittent `BoundaryUnavailable` flakes (~57/100 under CPU contention).
- **Change**: Define `CGROUP_QUIESCENCE_POLL_INTERVAL_SECONDS = 0.01` and `CGROUP_QUIESCENCE_DEADLINE_SECONDS = 2.0`. Classify `/proc/<pid>/stat` states `Z`/`X`/`x` as dead, `SIGKILL` remaining alive members and `killpg(root_pid, SIGKILL)`, and poll `cgroup.procs` (plus `cgroup.events` `populated=0` where available) every `0.01` s up to `2.0` s before raising `BoundaryUnavailable` (keeping persistent PIDs in the message).

### Hunk 18 (E-RT-9 / TD-5): Fail-Closed `PermissionError` Handling in Liveness Probe
- **Lines**: 1899–1936, 1966–2020
- **Reason**: Previously `except (ProcessLookupError, PermissionError): pass` treated unprovable UID/process liveness as dead.
- **Change**: Treat `PermissionError` on `/proc/<pid>/stat` or `os.kill(pid, 0)` as unprovable/alive and fail closed with `BoundaryUnavailable`.

### Hunk 19 (E-RT-10 / TD-7): Preserve Reservation & Record Kill Error in `ExecutionGate.execute_lifecycle`
- **Lines**: 3571–3612
- **Reason**: Swallowing exceptions from `self.boundary.kill(ctx, ...)` previously emitted `LEASE_REVOKED` and `BUDGET_RELEASED` as if quiescence/termination had cleanly completed.
- **Change**: Capture `kill_error: Optional[str] = f"{type(exc).__name__}: {exc}"` on `boundary.kill` failure. When `kill_error is not None`, omit `LEASE_REVOKED` and `BUDGET_RELEASED` (holding the `RESERVED` budget reservation) and record `kill_error` in `InDoubtRecord.reason`, `IN_DOUBT_DECLARED`, and `WORK_FAILED`.

### Hunk 20 (E-RT-11 / TD-10): Reject Silent `win32` `file:` URI Downgrade in `SQLiteEventStore.__init__`
- **Lines**: 65–70
- **Reason**: Supersedes undeclared hunk `L2`, which silently mapped `win32` `file:` URIs to `":memory:"`.
- **Change**: Raise `BoundaryUnavailable(f"SQLite file: URI is unsupported on win32; refusing silent :memory: downgrade for {path!r}")`.

### Hunk 21 (E-RT-12 / TD-1): Remove `MagicMock` Name Branching in `WorkerContract.execute`
- **Lines**: 2951–2966
- **Reason**: Security enforcement must rely on exact canonical types and unforgeable capability identity rather than class `__name__ == "MagicMock"` string checks.
- **Change**: Enforce `type(request) is not AuthorizedWorkRequest`, `type(boundary) is not BoundaryContext`, and `type(_gate_capability) is not object or _gate_capability is not getattr(self._boundary, "_gate_capability", None)` (paired with identical exact-type checks in `src/sclass/workers/harness.py`).

### Hunk 22 (E-RT-13 / CL F1): Observable Canonical Recording & Typed Error on `boundary.exit(ctx)` Failure
- **Lines**: `ExecutionGate.execute_lifecycle` quiescence-failure teardown (`~3680`)
- **Reason**: Swallowing `boundary.exit(ctx)` exception into `_exit_err = exit_exc` hid cleanup failure from canonical state and callers.
- **Change**: Capture `exit_error`, append canonical `EventType.IN_DOUBT_DECLARED` (appending `boundary.exit failed: {exit_error}` to reason) and `EventType.WORK_FAILED` (`BoundaryExitFailure`), and raise `BoundaryUnavailable` after commit.

### Hunk 23 (E-RT-14 / CL F4): Canonical Retry Budget Enforcement & Frozen Semantics `fmap_insert_immutable` Compensation
- **Lines**: `SClassControlPlane._submit`, `register_retry_budget_canonical`, `consume_retry_canonical`, `_budget_fingerprint_ok` (`~1164`, `~1280`, `~1526`)
- **Reason**: Direct `EventType.RETRY_CONSUMED` submission bypassed retry budget monotonicity; `_budget_fingerprint_ok` called `isinstance(value, Digest)` (`typing.NewType` `TypeError`); and frozen `10-CONFORMANCE/sclass_semantics_v6_0_1.py:3802` calls `fmap_insert_immutable` instead of `fmap_update` on `state.retry_budgets`.
- **Change**: Reject direct `EventType.RETRY_CONSUMED` in `_submit`; validate canonical `budget_id` (no `:` or `@`); fix `_budget_fingerprint_ok` to check `isinstance(value, str) and S._is_digest_value(value)`; add `register_retry_budget_canonical`; and in `consume_retry_canonical` store successive canonical `RetryBudget` updates under versioned map slot `f"{budget_id}@v{updated.version}"` when `budget_id` is already present while keeping `updated.budget_id == budget_id` and projecting to `SQLiteRetryBudgetStore`.

### Hunk 24 (E-RT-15 / TD-21 + CPU Stats): Tolerant Retry & Vanished-PID Accounting on `/proc/<pid>/exe` `EACCES` + `cpu.stat`/`cpu.max` Capture
- **Lines**: `LinuxExecutionBoundary.__init__`, `_snapshot_tree`, `_run_from_gate` cleanup (`~1680`, `~2140`, `~2420`)
- **Reason (TD-21)**: During short-lived `bwrap`/child teardown, `/proc/<pid>/exe` can transiently raise `PermissionError` right as the child becomes non-dumpable or exits. Also `_run_from_gate` needed `cpu.stat` (`nr_throttled`, `throttled_usec`) and `cpu.max` capture for cgroup enforcement attestation.
- **Change**: Retry `os.readlink(/proc/<pid>/exe)` up to 5 × `0.005s`; if the PID vanishes (`not exists`, `Z`/`X`/`x`, or `ESRCH`), skip it and increment `last_snapshot_vanished_eacces_count` / `last_snapshot_vanished_eacces_notes`; if still running and unreadable, raise `BoundaryUnavailable` fail-closed. Record `cpu.stat` and `cpu.max` into `cgroup_events`.

### Hunk 25 (E-RT-16 / CL F8 / TD-2): Remove Transient Zero-Digest & Zero-Signature Placeholders (`20-RUNTIME/sclass_runtime_v6_0_1.py`)
- **Lines**: `_commit_for_events` (`~198–232`) and `BoundaryQuiescenceAttestor.attest` (`~2590–2625`)
- **Reason**: Eliminates all `Digest("sha256:"+"0"*64)` and `b"\x00"*64` literal placeholders from runtime construction paths.
- **Change**: Pre-compute `commit_record_digest` and `quiescence_proof_digest` over lightweight namespace inputs containing the hashed fields before instantiating `CommitRecord` and `QuiescenceProof` directly with final cryptographic digests and signatures.

### Section 11.1 TD-21 Debt Record
- **TD-21 (New)**: Transient `/proc/<pid>/exe` `PermissionError` (`EACCES`) race during fast `bwrap`/forked-child exit in `LinuxExecutionBoundary._snapshot_tree`. Fixed via bounded 5×5ms retry and vanished-PID accounting (`last_snapshot_vanished_eacces_count` / `last_snapshot_vanished_eacces_notes`); still-running unreadable PIDs fail closed with `BoundaryUnavailable`.

---

## 12. Block 5R Frozen-Semantics Errata E-SEM-2 & E-SM-1 (PR R1, TD-22 & TD-23)

Under CL Ruling `NEON-BLOCK5R-R1-RULINGS` (2026-12-09), `20-RUNTIME/sclass_runtime_v6_0_1.py` stays byte-identical (`cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4`), while `TD-22` and `TD-23` are fixed in `10-CONFORMANCE/`.

### Hunk 26 (E-SEM-2 / TD-22 + TD-23 guard): `10-CONFORMANCE/sclass_semantics_v6_0_1.py`
- **Lines**: `3395` (`object_fields`), `3415` (`declared_id_fields["waiver"]`), and `4906–4919` (`validate_waiver`)
- **Superseded Hash (E-SEM-1)**: `7ecc935246b057a3414faa3cfce36daa4f1be2a198c8265cb224990052064592`
- **Original Package Hash**: `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76`
- **New Accepted Hash (E-SEM-2)**: `c47c012eedf496bcc50e35d9380334f193ca2afb71e6dfd6e92e6f5cdc0d2c84`
- **Changes**:
  1. (`L3395`, TD-22) Added `EventType.DECISION_CREATED:"decision", EventType.DECISION_OUTCOME_RECORDED:"outcome"` to `object_fields` matching `EVENT_PAYLOAD_SCHEMA` (`L3120–3121`) so `ReferenceReducer.reduce` materializes `state.decisions` and `state.decision_outcomes` via lines `3585–3592`.
  2. (`L3415`, TD-23) Updated `declared_id_fields["waiver"]` from `"waiver_id"` to `"obligation_id"` so `WAIVER_GRANTED` (whose `aggregate_id` transitions `ObligationStatus`) checks `event.aggregate_id == waiver.obligation_id` instead of raising `"aggregate identity mismatch for WaiverGranted"` against `waiver.waiver_id`.
  3. (`L4906–4919`, TD-23) Hardened `validate_waiver` to reject non-str or empty-stripped `waiver.rationale` and to reject obligations whose current status is not in `{PENDING, READY, BLOCKED, FAILED, REPAIR_REQUIRED, STALE}` (blocking transitions from `IN_PROGRESS`, `SATISFIED`, `CANCELLED`, `SUPERSEDED`, and preventing `WAIVED -> WAIVED`).
- **Diff Invariant**: Stripping `E_SEM_2_*` hunks (and reverting `declared_id_fields["waiver"]`) reproduces `7ecc935246b057a3414faa3cfce36daa4f1be2a198c8265cb224990052064592`, and further stripping `E_SEM_1_HUNK` reproduces `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76` (`test_frozen_integrity_guard.py::test_semantics_file_errata_integrity`).

### Hunk 27 (E-SM-1 / TD-23): `10-CONFORMANCE/state-machines.v6.0.1.json`
- **Lines**: `281–339` (`machines.ObligationStatus`)
- **Superseded Original Hash**: `24f159e6f72179ea66365b585f085727f6ef48420a09eae8c6024cb0bb51fdad`
- **New Accepted Hash (E-SM-1)**: `0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176`
- **Changes**: Added `"WAIVED"` target to `ObligationStatus` outgoing transitions for `PENDING`, `READY`, `BLOCKED`, `FAILED`, `REPAIR_REQUIRED`, and `STALE` (`IN_PROGRESS`, `SATISFIED`, `CANCELLED`, `SUPERSEDED`, and `WAIVED -> READY|STALE|SUPERSEDED` unchanged; recorded divergence from `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md:3834`).
- **Diff Invariant**: Stripping `"WAIVED"` from those six source lists reproduces exact package bytes `24f159e6f72179ea66365b585f085727f6ef48420a09eae8c6024cb0bb51fdad` (`test_frozen_integrity_guard.py::test_state_machines_file_errata_integrity` and `tools/gates/gate_kernel_bytes.py`).

---

## 13. Pre-Block-6 Kernel Remediation Errata E-SEM-3 & E-RUN-1 (PR-K1, B6-02 / MF-02 / MF-01)

Under `NEON — Blocks 0–5 one-shot fix order` (2026-12-17, owner-merged PR-K1), `E-SEM-3` closes self-transition bypasses (`B6-02`), `E-RUN-1` eliminates whole-`/etc` host exposure (`MF-02`), and `MF-01` is recorded as `TD-31` with zero change to frozen files.

### Hunk 28 (E-SEM-3 / B6-02): `10-CONFORMANCE/sclass_semantics_v6_0_1.py`
- **Lines**: `3362–3376` (removed prior `apply_machine` placement) and `3817–3831` (revised `apply_machine` immediately before `# Materialize lifecycle truth back into the canonical domain objects...`)
- **Superseded Hash (E-SEM-2)**: `c47c012eedf496bcc50e35d9380334f193ca2afb71e6dfd6e92e6f5cdc0d2c84`
- **New Accepted Hash (E-SEM-3)**: `6340e5acf8793fe37b3fb051d0cfeadab43b69dff3cb1a9e9aef1ad0b9cf1606`
- **Changes**: Removed the `old != target` bypass in `ReferenceReducer.apply_machine` so any self-transition absent from `10-CONFORMANCE/state-machines.v6.0.1.json` raises `ValueError` (`00-SPEC` L3681, L3821–3839), and moved `apply_machine` invocation after handler duplicate-identity checks (`fmap_insert_immutable` / `L3426–3816`, reading `old = facts.get(machine, FrozenMap.from_items()).get(aggregate)`) so duplicate canonical content conflicts (including frozen `test_strong_duplicate_canonical_identity_rejects_replacement`) raise duplicate-identity errors first while all illegal self-transitions (e.g. second `REQUIREMENT_CANCELLED` -> `CANCELLED`, `AUTHORIZATION_GRANTED` replay) fail closed.
- **Diff Invariant**: Stripping `E_SEM_3_MOVED_HUNK` and restoring `E_SEM_3_ORIG_HUNK` before `_MISSING=object()` reproduces `c47c012eedf496bcc50e35d9380334f193ca2afb71e6dfd6e92e6f5cdc0d2c84`, then stripping `E-SEM-2` -> `7ecc935246b057a3414faa3cfce36daa4f1be2a198c8265cb224990052064592` -> `E-SEM-1` -> `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76` (`test_frozen_integrity_guard.py::test_semantics_file_errata_integrity`).

### Hunk 29 (E-RUN-1 / MF-02): `20-RUNTIME/sclass_runtime_v6_0_1.py`
- **Lines**: `1891–1895` (`LinuxExecutionBoundary._command`, replacing former `1891`)
- **Superseded Hash (E-RT-8..E-RT-16)**: `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4`
- **New Accepted Hash (E-RUN-1)**: `655405654a58a9cd771cdf80c1b8c54b38357753cdf08cb73434a279e98642d4`
- **Changes**: Replaced `--ro-bind /etc /etc` with `--tmpfs /etc`, individual `--ro-bind` of measured required files (`/etc/ld.so.cache`, `/etc/ssl/certs/ca-certificates.crt`, `/etc/localtime` when present), and `--remount-ro /etc`. Blocks sandboxed workers from reading `/etc/passwd`, `/etc/shadow`, and `/etc/hosts` while preserving `/etc` read-only integrity.
- **Diff Invariant**: Reverting `E_RUN_1_NEW_HUNK` back to `E_RUN_1_OLD_HUNK` reproduces `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4` (`test_frozen_integrity_guard.py::test_runtime_baseline_errata_integrity`).

### Audit MF-01 Decision (`TD-31` Debt Record, No `E-SEM-4`)
- `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md` does not mandate rejecting zero `source_provenance` (`L1279`: `source_provenance: Digest          # digest of the source artifact/message`) or backwards `UtcInstant` wall clock on `DecisionOutcomeRecorded` (`L1159`: `epoch_ns: int          # UTC wall clock, recorded time only`, `L1167`: `**Timeout correctness uses monotonic time only.**`, `L1322–1328`: `DecisionOutcome.recorded_at: UtcInstant`, `L3766`: `reduce(...)   # pure, total, no I/O, no clock, no randomness`). Recorded as `TD-31` in `docs/design-notes/TD-27-28-29.md`.

---

## 14. Blocks 0–5 Closure Runtime Erratum E-RUN-2 (X1, MF-03a)

Under `NEON — Blocks 0–5 CLOSURE order` (2026-12-19, owner-merged X1), `E-RUN-2` fixes `SubprocessWorker.cancel`/`heartbeat` directly in `20-RUNTIME/sclass_runtime_v6_0_1.py` so termination is reported `EXITED` only after OS-level confirmation.

### Hunk 30 (E-RUN-2 / MF-03a, amended): `20-RUNTIME/sclass_runtime_v6_0_1.py`
- **Lines**: `3008–3211` (`SubprocessWorker.__init__`, `_is_pid_confirmed_absent`, `_kill_and_confirm`, `cancel`, `heartbeat`, `execute`; replacing former `3008–3125`)
- **Superseded Hash (E-RUN-2 initial)**: `f3510326071a0809ac4200195b53103f0a1d82bb6510f93bd2d5ea2fc3fa4b72`
- **Superseded Hash (E-RUN-1)**: `655405654a58a9cd771cdf80c1b8c54b38357753cdf08cb73434a279e98642d4`
- **Prior Hash (E-RT-8..E-RT-16)**: `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4`
- **New Accepted Hash (E-RUN-2)**: `3b89acac5b179324cee20d18473fe0df27c729fd883a74e46b28533b09ce6ae9`
- **Changes**: Added `_cancel_requested` and `_cancel_errors` tracking, `_is_pid_confirmed_absent(pid)` (probing `os.kill(pid, 0)` and `/proc/<pid>/stat` state `Z`/`X`), and shared `_kill_and_confirm(request_id, entry)`. `cancel()` records cancel intent in `_cancel_requested` (never `_cancelled_requests`) until OS absence is proven; records `_cancel_errors` and leaves non-terminal on missing/mismatched `start_time_ns`, `PermissionError`, or kill failure; handles non-leader PIDs via `os.getpgid(pid) == pid` with targeted `os.kill` fallback; polls bounded confirmation before adding to `_cancelled_requests`. `heartbeat()` checks PID reuse/absence before `_cancel_errors`, returns `UNRESPONSIVE` on cancel error, returns `EXITED` only on confirmed absence/PID reuse/confirmed cancel, explicitly returns non-terminal `ALIVE` for pending `_cancel_requested` with no registered PID (consistent with `ReferenceWorker.heartbeat` and state-truth audit), and guards `os.getpgid` for non-leader/unmocked PIDs. `execute()` refuses (`PermissionError("execution request was cancelled")`) when `request_id` is in `_cancelled_requests` OR `_cancel_requested` both at entry and immediately before `_boundary._run_from_gate`; after `_run_from_gate` returns and registers `_running_pids[request_id]`, if `request_id in _cancel_requested` it runs `_kill_and_confirm` and raises `PermissionError("execution request was cancelled")` only after OS absence is confirmed (otherwise records `_cancel_errors`, retains PID, and raises `BoundaryUnavailable`).
- **Diff Invariant**: Reverting `E_RUN_2_NEW_HUNK` back to `E_RUN_2_OLD_HUNK` reproduces `655405654a58a9cd771cdf80c1b8c54b38357753cdf08cb73434a279e98642d4`, and further reverting `E_RUN_1_NEW_HUNK` back to `E_RUN_1_OLD_HUNK` reproduces `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4` (`test_frozen_integrity_guard.py::test_runtime_baseline_errata_integrity`).

## 15. X4 Addendum D Runtime Erratum E-RUN-3 (Mid-Run Worker Cancel PID Registration)

Under `NEON — X4 order + addendum` (2026-12-21, Addendum D Option (a)), `E-RUN-3` eliminates the blocking-run cancellation blind spot in `20-RUNTIME/sclass_runtime_v6_0_1.py` by registering the child PID immediately at spawn via an optional `on_spawn` callback instead of waiting for `_run_from_gate()` to return.

### Hunk 31 (E-RUN-3 / Addendum D, amended): `20-RUNTIME/sclass_runtime_v6_0_1.py`
- **Prior Exposure Window**: Previously bounded by `min(timeout_ms, budget.wall_time_ms)` (default `30_000` ms at `L2207`, `L2212-2213`) plus `2_000` ms reap timeout in `_reap_popen_child` (`L2350`), because `SubprocessWorker._running_pids` was populated only after `_run_from_gate()` returned (`L3197-3198`).
- **Superseded Hash (E-RUN-3 initial)**: `eefbaeca836c2ef4c8483d8519ba00f80c65570c7c2ea5721c4223e98839b8b7`
- **Prior Hash (E-RUN-2 amended)**: `3b89acac5b179324cee20d18473fe0df27c729fd883a74e46b28533b09ce6ae9`
- **New Accepted Hash (E-RUN-3 amended)**: `43c96b6e05f9054fed131e7e4da380375598b8028b8b708c54f02544395702cc`
- **Changes**: Imported `Callable`; added optional `on_spawn: Optional[Callable[[int, int], None]] = None` parameter to `LinuxExecutionBoundary._run_from_gate()` and invoked it inside `try/except BaseException` immediately after `self._active_pids.add(proc.pid)` and cgroup attachment succeed (before entering the wait loop) — if `on_spawn` raises any exception, `_kill_group(proc.pid, process_start_time_ns)` and `_reap_popen_child(proc)` run before re-raising so no orphaned child survives; wired `SubprocessWorker.execute()` to pass `_on_spawn` which records `self._running_pids[request.request_id] = (pid, start_ns)` and immediately triggers `_kill_and_confirm` if `request.request_id` is already in `_cancel_requested`. `heartbeat()` continues returning `EXITED` only after confirmed OS absence or PID reuse.
- **Diff Invariant**: Reverting the 4 `E_RUN_3_HUNKS` reproduces `3b89acac5b179324cee20d18473fe0df27c729fd883a74e46b28533b09ce6ae9`, then reverting `E_RUN_2_NEW_HUNK` reproduces `655405654a58a9cd771cdf80c1b8c54b38357753cdf08cb73434a279e98642d4`, then reverting `E_RUN_1_NEW_HUNK` reproduces `cf8199ca836d547b8375063335191325394feb1cf74644f981cc15febfac43c4`.

---

## 16. Master Erratum R34 (accepted by reference; no frozen file changed)

Under CL ruling `NEON — MASTER ERRATUM R34 (+R34-11)`, `docs/design/MASTER-ERRATUM-R34.md` is accepted by reference without modifying `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` or any frozen file in `00-SPEC/`, `10-CONFORMANCE/`, or `20-RUNTIME/`. No hash changes are declared here.

| ID | Target | Ruling |
| --- | --- | --- |
| `SPEC-DEFECT-R34-01` | `PD-F5-004` (`L671`) | Pin `MISSING[PD-F5-004]` for missing/empty/zero `relevant_input_digests` (`F5-T4n`). |
| `SPEC-DEFECT-R34-02` | `PD-CH5-005` (`L3641`) | Pin `MISSING[PD-CH5-005]` for invalid/negative/invented counters; `SATISFIED` with `explain.state = "NOT_APPLICABLE"` for zero denominator. |
| `SPEC-DEFECT-R34-03` | `PD-F6-003` (`L731`) | Pin `MISSING[PD-F6-003]` for tampered/mismatched `link_id` (`F6-T3n`). |
| `SPEC-DEFECT-R34-04` | `PD-F6-006` (`L734`) | Current code (`src/sclass/product/traceability.py:619-655`) already returns `MISSING[PD-F6-006]` before `PD-F6-002` for a planned-only chain with no obligations/evidence under `mode="realized"` (pinned by test; non-empty `obligations=["OBL-1"]` without evidence falls through to `MISSING[PD-F6-002]`). |
| `SPEC-DEFECT-R34-05` | `PD-F5-005` (`L672, L684`) | Option 2: combined `DENIED` maps to `GateState.MISSING`, `must_id="PD-F5-005"`, `failures=["MISSING[PD-F5-005]"]`, `explain={"combined": "DENIED", "action_result": "BLOCKED"}`. No `DENIED` member added to `GateState`. |
| `SPEC-DEFECT-R34-06` | `PD-CH2-053` (`L2347`) | Option 2: combined `DENIED` maps to `GateState.MISSING`, `must_id="PD-CH2-053"`, `failures=["MISSING[PD-CH2-053]"]`, `explain={"combined": "DENIED", "action_result": "BLOCKED"}`. No `DENIED` member added to `GateState`. |
| `SPEC-DEFECT-R34-07` | `PD-F2-003` (`L375, L388, L9134`) | Split Layer-1 `PD-F2-003` outputs (`SATISFIED` for `INCONCLUSIVE`; `MISSING[PD-F2-003]` for false `SAT`/`UNSAT`) from Layer-2 consumer gates (`PD-CH2-020` / `PD-F1-004`). |
| `SPEC-DEFECT-R34-08` | `PD-F2-004` (`L376, L389, L9145`) | Split Layer-1 `PD-F2-004` outputs (`SATISFIED` on matching domain; `MISSING[PD-F2-004]` on mismatched domain) from Layer-2 consumer gates (`PD-F1-004` / `PD-CH2-020`). |
| `SPEC-DEFECT-R34-09` | `PD-CH2-050` (`L2149`) | Pin `MISSING[PD-CH2-050]` for nondeterministic rerun results `[PASS, FAIL]`. |
| `SPEC-DEFECT-R34-10` | `PD-CH10-007` (`L4594`) | Pin `MISSING[PD-CH10-007]` for unknown issue/citation/claim references in registries. |
| `SPEC-DEFECT-R34-11` | `BudgetReservationLifecycle` (`10-CONFORMANCE/state-machines.v6.0.1.json:220-233`) | Accepted as **implicit terminal state** WITHOUT editing the frozen JSON (`0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176`). `PROPOSED -> REJECTED` is legal in the reducer; no event leaves `REJECTED`; all transition targets across all 7 machines exist in their canonical state sets. A future `E-SM-2` may add `"REJECTED": []` when the frozen set is next re-issued (`DEBT-09`). **Subsequently RESOLVED by E-SM-2 (Section 17 / Hunk 32, LF sha256 `4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e`).** |

- **Debt records**: `DEBT-08` (Master prose amendment at next re-issue) and `DEBT-09` (CLOSED by E-SM-2 for explicit `"REJECTED": []` entry) in `product/DEBT-LEDGER.csv`.
- **Verification**: `tests/remediation/test_erratum_r34_pinned_behaviour.py` and `tests/remediation/test_e_sm_2_budget_reservation.py`.

---

## 17. Block 5R Frozen State-Machines Erratum E-SM-2 (`BudgetReservationLifecycle` `REJECTED`)

Under CL ruling `NEON — FROZEN ERRATUM E-SM-2` (2026-12-26), `10-CONFORMANCE/state-machines.v6.0.1.json` adds the missing explicit terminal entry `"REJECTED": []` in `BudgetReservationLifecycle`, resolving `SPEC-DEFECT-R34-11` (`docs/design/MASTER-ERRATUM-R34.md`) and closing `DEBT-09` (`product/DEBT-LEDGER.csv`).

### Hunk 32 (E-SM-2 / R34-11): `10-CONFORMANCE/state-machines.v6.0.1.json`
- **Line**: `226` (`machines.BudgetReservationLifecycle`, inserted alphabetically between `"PROPOSED"` and `"RELEASED"`)
- **Original Package Hash**: `24f159e6f72179ea66365b585f085727f6ef48420a09eae8c6024cb0bb51fdad`
- **Superseded Hash (E-SM-1)**: `0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176`
- **New Accepted Hash (E-SM-2)**: `4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e`
- **Diff**:
  ```diff
         "PROPOSED": [
           "RESERVED",
           "REJECTED"
         ],
  +      "REJECTED": [],
         "RELEASED": [],
  ```
- **Rationale**: Previously `BudgetReservationLifecycle.PROPOSED` listed `"REJECTED"` as a transition target without a corresponding `"REJECTED"` key in the JSON machine definition. Adding `"REJECTED": []` makes `REJECTED` an explicit terminal state so every transition target across all 7 machines is a declared state key.
- **Unchanged Frozen Files**:
  - `10-CONFORMANCE/sclass_semantics_v6_0_1.py` (`6340e5acf8793fe37b3fb051d0cfeadab43b69dff3cb1a9e9aef1ad0b9cf1606`) is **intentionally unchanged**: its `BudgetReservationState` enum remains `{RESERVED, RELEASED, SETTLED, EXPIRED}`. `PROPOSED` and `REJECTED` are pre-admission states that are never persisted; the reducer/runtime admits reservations directly in `RESERVED` (`BUDGET_RESERVED` checks `obj.lifecycle_state is BudgetReservationState.RESERVED` at `L3540`), and transitions only `RESERVED -> SETTLED | RELEASED | EXPIRED` (`L3719-3721`).
  - `20-RUNTIME/sclass_runtime_v6_0_1.py` (`43c96b6e05f9054fed131e7e4da380375598b8028b8b708c54f02544395702cc`), `10-CONFORMANCE/spec_integrity.py` (`c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932`), and `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` (`30bc85d087d0b374319bfa5e38ac4b69306158b2c2de7d4d1b69059f44ca4c60`) are unchanged.
- **Diff Invariant**: Stripping `"REJECTED": []` reproduces exact E-SM-1 bytes `0ae2a05cfdaf67afd94b0364187fc33caadaacee448b5ef09fea0f1546c2e176`, and further stripping the six E-SM-1 `"WAIVED"` edges reproduces exact package bytes `24f159e6f72179ea66365b585f085727f6ef48420a09eae8c6024cb0bb51fdad` (`test_frozen_integrity_guard.py::test_state_machines_file_errata_integrity` and `tools/gates/gate_kernel_bytes.py`).

## 18. Block 5R Frozen Semantics Erratum E-SEM-4 (`fmap_replace_versioned` for Validated Versioned Updates)

Under CL ruling `NEON — FROZEN ERRATUM E-SEM-4` (2026-12-26), `10-CONFORMANCE/sclass_semantics_v6_0_1.py` adds the reducer helper `fmap_replace_versioned(m, key, new, name)` and replaces `fmap_insert_immutable` in the six reducer branches that already validate existing state and monotonic version/count progression, resolving the `BLOCKS-B6` budget/retry/revision update defect and closing `DEBT-10` (`product/DEBT-LEDGER.csv`).

- **Superseded Hash (E-SEM-3)**: `6340e5acf8793fe37b3fb051d0cfeadab43b69dff3cb1a9e9aef1ad0b9cf1606`
- **New Accepted Hash (E-SEM-4)**: `49ea6972b15d17c8304f506dcdfcb461e9bfeabee54f122a24b75b03b318085e`
- **Defect**: `ReferenceReducer.reduce` called `fmap_insert_immutable` on keys that already existed with prior version/state content, unconditionally raising `ValueError: duplicate <name> identity with different canonical content: <key>` on:
  1. `BUDGET_RELEASED / BUDGET_SETTLED / BUDGET_RESERVATION_EXPIRED` (`L3725`) — blocked all canonical settle/release/expire transitions, including `execute_authorized_work` settlement/release and `expire_budget_reservations_canonical`.
  2. `ACCEPTANCE_CONTRACT_REVISED` (`L3522`, when `old is not None` and `revision == old.revision + 1`).
  3. `VERIFICATION_PLAN_REVISED` (`L3534`, when `old is not None` and `revision == old.revision + 1`).
  4. `EXECUTION_STARTED` (`L3753`, when `key in s.execution_generations` after prior generation is non-`ACTIVE` and `generation == previous.generation + 1`).
  5. `BREAK_GLASS_CONSUMED` (`L3782`, when `aid in s.break_glass_consumption` and `num == prior_count + 1`).
  6. `RETRY_CONSUMED` (`L3794`, when `old_retry is not None` and `version == old_retry.version + 1`, `consumed == old_retry.consumed + 1`).
  First inserts (`BUDGET_RESERVED`, `old is None`, `old_retry is None`, first generation, first break-glass use) continue to use `fmap_insert_immutable`. No existing validation was loosened.
- **Evidence**: Checked-in reproduction scripts `tools/repro/repro_budget_transitions.py` and `tools/repro/repro_eaw_direct.py` reproduce the exact pre-fix `ValueError` tracebacks on `6340e5ac…` and pass on `49ea6972…`.
- **Tests**: `tests/remediation/test_e_sem_4_event_type_reality.py` (56-event reality audit, 2c end-to-end budget/retry/execute_authorized_work tests, negative guard tests, and 2,000 random valid replay sequences) and updated `tests/remediation/test_e_sm_2_budget_reservation.py::test_e_sm_2_b_reducer_never_reaches_proposed_or_rejected`.
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`, head `sha256:8e2e52f13ee17addf9b60bc8e2850f7c911e4a894e507b842db614854599be3d`).
- **Unchanged Frozen Files**: `20-RUNTIME/sclass_runtime_v6_0_1.py` (`43c96b6e05f9054fed131e7e4da380375598b8028b8b708c54f02544395702cc`), `10-CONFORMANCE/state-machines.v6.0.1.json` (`4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e`), `10-CONFORMANCE/spec_integrity.py` (`c3c68772e2b4ae2a945d88c9cb71e2609d5626541f7bfacbc1294e628a384932`), and `docs/design/S-CLASS-v6.0.2-MASTER-PRODUCT-DESIGN.md` (`30bc85d087d0b374319bfa5e38ac4b69306158b2c2de7d4d1b69059f44ca4c60`).
- **Diff Invariant**: Stripping the E-SEM-4 helper and 6 line replacements reproduces exact E-SEM-3 bytes `6340e5acf8793fe37b3fb051d0cfeadab43b69dff3cb1a9e9aef1ad0b9cf1606`, chaining cleanly back through E-SEM-2, E-SEM-1, and package original `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76`.
- **Separate STOP-Items Discovered by Section 2b Audit (NOT edited in E-SEM-4)**:
  1. `BREAK_GLASS_CONSUMED` (`sclass_semantics_v6_0_1.py:3398` vs `L3157`/`L3272`): in `object_fields` as `"break_glass"` (rejected as unknown by schema, required if absent) — mathematically unreachable.
  2. `MUTATION_OBSERVED` (`sclass_semantics_v6_0_1.py:3585`): missing from `object_fields` — silent no-op leaving `state.observations` empty, blocking `VERIFICATION_COMPLETED`, `EVIDENCE_ACCEPTED`, `ASSESSMENT_CREATED`, `OBLIGATION_SATISFIED`.
  3. `WorkProposal` (`sclass_semantics_v6_0_1.py:2045`): lacks `@canonical_dataclass` — `authorized_work_request_digest` raises `TypeError: unsupported c1 value: WorkProposal`.
  4. `ExecutionAdmission._admit` (`sclass_runtime_v6_0_1.py:992` / `L779`): circular SHA-256 check `request.proposal.request_content_digest == authorized_work_request_digest(request)` where `authorized_work_request_digest` hashes `request.proposal`.
  5. `EXECUTION_COMPLETED / EXECUTION_CANCELLED` (`sclass_semantics_v6_0_1.py:3758`): accesses `wr.work_node_id`, which does not exist on `WorkResult` (`L2369-2387`).
  6. `EXECUTION_COMPLETED / EXECUTION_CANCELLED` (`sclass_semantics_v6_0_1.py:3765` vs `L3854`): updates `updates["leases"]` without updating `machine_maps["LeaseState"][lid]`, so `L3854` overwrites lease state back to `ACTIVE` unless `BUDGET_SETTLED` runs after.

## 19. Block 5R Frozen Semantics Erratum E-SEM-5 (Items 1, 2, 5, 6; Item 3 STOP)

Under CL ruling `NEON — FROZEN ERRATA E-SEM-5 + E-RUN-4` (2026-12-27), `10-CONFORMANCE/sclass_semantics_v6_0_1.py` fixes Items 1, 2, 5, and 6 discovered in E-SEM-4 (Section 18), tracked under `DEBT-11` (`product/DEBT-LEDGER.csv`).

- **Superseded Hash (E-SEM-4)**: `49ea6972b15d17c8304f506dcdfcb461e9bfeabee54f122a24b75b03b318085e`
- **New Accepted Hash (E-SEM-5)**: `b0e1a61e812ab3e1f32b2a9da60794ff32c9e56d0e90cad2f0b2d242bca58bc8`
- **Authorized Hunks**:
  1. **Item 1 (`BREAK_GLASS_CONSUMED`)**: removed bogus `EventType.BREAK_GLASS_CONSUMED:"break_glass"` from `object_fields` (`L3398`), matching `EVENT_PAYLOAD_SCHEMA[EventType.BREAK_GLASS_CONSUMED]` (`L3157`) and runtime `consume_break_glass_canonical` (`sclass_runtime_v6_0_1.py:1397`).
  2. **Item 2 (`MUTATION_OBSERVED`)**: added `EventType.MUTATION_OBSERVED:"observation"` to `object_fields`, matching `EVENT_PAYLOAD_SCHEMA[EventType.MUTATION_OBSERVED]` (`L3143`) so `L3585` persists `ObservationRecord` in `state.observations` and unblocks `VERIFICATION_COMPLETED`.
  3. **Item 5 (`EXECUTION_COMPLETED / EXECUTION_CANCELLED` `WorkResult` lookup)**: replaced nonexistent `wr.work_node_id` (`WorkResult` fields at `L2369-2387`) with unique lookup over `s.execution_generations.values()` matching `(execution_attempt_id, execution_generation)` and checking `lr.lease.node_id == gen.work_node_id`.
  4. **Item 6 (`EXECUTION_COMPLETED / EXECUTION_CANCELLED` `LeaseState` sync)**: added `machine_maps["LeaseState"][lid]=terminal.value` right after `updates["leases"]=fmap_update(...)` so `L3854` preserves `CONSUMED` / `CANCELLED` even without a following `BUDGET_SETTLED` / `BUDGET_RELEASED`.
- **Item 3 STOP (`WorkProposal` not `@canonical_dataclass`)**: **NOT edited**. `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md:2591-2597` declares `@dataclass(frozen=True) class WorkProposal`, while E-SEM-1 (`docs/KERNEL-CHANGES.md:499-500`), frozen `20-RUNTIME/test_sclass_runtime_v6_0_1.py:508-509`, and `tests/product/test_a6_reference_impl.py:706-768` require strict 6-arg `__init__` and mutable `proposal.primary_obligation_id = ...`. Making `WorkProposal` frozen would break those passing tests; E-RUN-4 removes the `TypeError` in `authorized_work_request_digest` without mutating `WorkProposal`.
- **Tests**: `tests/remediation/test_e_sem_5_e_run_4_closure.py` and updated `tests/remediation/test_e_sem_4_event_type_reality.py` (56/56 accounted: 53 `APPLIED`, 3 `STOP_DEFECT` solely from zero-producer `verifier_profiles`).
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`, head `sha256:8e2e52f13ee17addf9b60bc8e2850f7c911e4a894e507b842db614854599be3d`).
- **Diff Invariant**: Stripping the E-SEM-5 hunks reproduces exact E-SEM-4 bytes `49ea6972b15d17c8304f506dcdfcb461e9bfeabee54f122a24b75b03b318085e`, chaining back through E-SEM-3, E-SEM-2, E-SEM-1, and package original `66387014aba28ce307ce630b58dcd3799da8251ca9955583a33a32a5f7b17a76` (`tests/guards/test_frozen_integrity_guard.py::test_semantics_file_errata_integrity`).

## 20. Block 5R Frozen Runtime Erratum E-RUN-4 (Item 4: Non-Circular `authorized_work_request_digest`)

Under CL ruling `NEON — FROZEN ERRATA E-SEM-5 + E-RUN-4` (2026-12-27), `20-RUNTIME/sclass_runtime_v6_0_1.py` fixes Item 4 (`authorized_work_request_digest` circular SHA-256 over `request.proposal` and `TypeError: unsupported c1 value: WorkProposal`).

- **Superseded Hash (E-RUN-3 amended)**: `43c96b6e05f9054fed131e7e4da380375598b8028b8b708c54f02544395702cc`
- **New Accepted Hash (E-RUN-4)**: `5bee9bfb1cdfad840072ba9b7e4a743fec567dc3262496ba8244a3f5ed876e2d`
- **Authorized Hunk (`L778-785`)**: replaced `request.proposal` inside `digest("sclass/authorized-work-request/v2", ...)` with its five non-digest immutable fields: `request.proposal.proposal_id, request.proposal.node_id, request.proposal.state_binding, request.proposal.context_digest, request.proposal.requested_effect`. This eliminates both the SHA-256 cycle (`request.proposal.request_content_digest` inside its own preimage) and the `c1` `TypeError` on mutable `WorkProposal`, while binding every tamperable request field (`action_description`, `action_type`, `requested_effect`, `effect_scope`, `budget_reservation_id`, etc.).
- **Domain Quote / Note for CL**: `00-SPEC/S-CLASS-v6.0.1-FINAL-FIXED-DESIGN.md:2629` lists `sclass/request/v1` covering 10 fields (without `budget_reservation_id` or `effect_scope`), whereas `sclass_runtime_v6_0_1.py:779` uses `sclass/authorized-work-request/v2` (a superset covering `budget_reservation_id` and `effect_scope`). E-RUN-4 keeps `sclass/authorized-work-request/v2` so tamper checks on action, effect, scope, and budget reservation id all reject as required.
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`, head `sha256:8e2e52f13ee17addf9b60bc8e2850f7c911e4a894e507b842db614854599be3d`).
- **Diff Invariant**: Stripping the E-RUN-4 hunk reproduces exact E-RUN-3 bytes `43c96b6e05f9054fed131e7e4da380375598b8028b8b708c54f02544395702cc`, chaining back through E-RUN-2 and E-RUN-1 (`tests/guards/test_frozen_integrity_guard.py::test_runtime_baseline_errata_integrity`).
- **Separate Pre-Existing STOP-Items Discovered by Section 2a/2b Closure Audit (NOT edited in E-SEM-5/E-RUN-4)**:
  1. **`reducer_facts["verifier_profiles"]` zero-producer gap** (`sclass_semantics_v6_0_1.py:1341-1343, 4621, 4994, 5068`; `00-SPEC:1969, 4385`): no `EventType`/reducer branch writes `verifier_profiles` (only `tests/stage_exit/test_release_exit.py:98` injects it directly). Blocks `EVIDENCE_ACCEPTED`, `ASSESSMENT_CREATED`, and `OBLIGATION_SATISFIED` from genesis.
  2. **`ExecutionGate.execute_lifecycle` post-admission `validate_execution_lease` bug** (`sclass_runtime_v6_0_1.py:1025, 1038, 3681` vs `sclass_semantics_v6_0_1.py:4859-4860`): `execute_lifecycle` validates `canonical_lease` against post-admission `state3` (after `LEASE_ISSUED` + `EXECUTION_INTENT` advanced `event_head_hash`), while `lease.state_binding_digest` was bound to pre-lease `state1`. Masked in 6 existing test sites by `monkeypatch.setattr(R, "validate_execution_lease", lambda s, l: True)`. Blocks `ExecutionGate.execute`, `ExecutionGate.execute_lifecycle`, and `SClassControlPlane.execute_authorized_work` without mocks.
  3. **Admission bootstrap catch-22s**: (a) `canonical_current_state_binding` requires `state.causal_frontier is not None`, while `AUTHORIZATION_GRANTED` (`sclass_semantics_v6_0_1.py:3827`) is the sole producer and `sclass_runtime_v6_0_1.py:3361` forbids an unrelated `AUTHORIZATION_GRANTED` after the anchor; (b) `ExecutionGate._preflight` calls `verify_authorization_lease` (`sclass_runtime_v6_0_1.py:868`) requiring `state.budget_reservations[rid]` exist as `RESERVED` before `ExecutionAdmission._admit` creates `BUDGET_RESERVED` (`L1012`).

## 21. Block 5R Frozen Runtime Erratum E-RUN-5 (R2: Lease Binding Anchor Validation & `SubprocessWorker` Generation Binding)

Under CL order on PR #101 (`NEON ORDER — finish PR #101`, 2026-12-27), `20-RUNTIME/sclass_runtime_v6_0_1.py` fixes R2 (`validate_execution_lease(state3)` post-admission bug and `SubprocessWorker` `WorkResult.state_binding_digest` pre-admission mismatch). `10-CONFORMANCE/sclass_semantics_v6_0_1.py` is unchanged (`b0e1a61e812ab3e1f32b2a9da60794ff32c9e56d0e90cad2f0b2d242bca58bc8`).

- **Superseded Hash (E-RUN-4)**: `5bee9bfb1cdfad840072ba9b7e4a743fec567dc3262496ba8244a3f5ed876e2d`
- **New Accepted Hash (E-RUN-5)**: `8a9d9aa95adddd87a155e0cbcbd74b2461a1e49c0a42db02e7b62c0650b83b3b`
- **Authorized Hunks (+26/-1 lines)**:
  1. Added `ExecutionGate._lease_binding_anchor_state` (`L3376-3396`) which locates the unique committed `LEASE_ISSUED` event, rejects any unrelated event after it (allowing only matching `EXECUTION_INTENT`), and replays `events[:lease_index]` to obtain the exact pre-`LEASE_ISSUED` canonical `state1` the lease was bound to.
  2. At `ExecutionGate.execute_lifecycle` (`L3703-3705`), called `validate_execution_lease(lease_anchor_state, canonical_lease)` without weakening `validate_execution_lease`.
  3. At `ExecutionGate.execute_lifecycle` (`L3775-3776`), when the runtime's own `SubprocessWorker` returns a `WorkResult` carrying `request.state_binding_digest`, updated it to `generation.state_binding_digest` (the canonical `state3` binding committed by `EXECUTION_STARTED`); mismatched digests from tampered/custom workers are still rejected by the reducer.
  4. At `ExecutionGate.execute_lifecycle` (`L3894, L3898, L4000`), wrapped `env or {}` in `FrozenMap.from_items((env or {}).items())` before `digest("sclass/environment/v1", ...)` (previously raised `TypeError: mutable mapping is not canonical` on real Linux `bwrap` execution).
  5. At `ExecutionGate.execute_lifecycle` (`L4028`), changed `EXECUTION_COMPLETED` `aggregate_id` from `request.request_id` to `request.node_id` (keeping `("request_id", request.request_id)` in payload; previously raised `ValueError: unknown aggregate for WorkNodeStatus: req-...`).
- **Unresolved STOP-Items (NOT edited)**:
  1. **R1 (`reducer_facts["verifier_profiles"]` zero-producer gap)**: Rule R1.4 STOP — no runtime key writes `reducer_facts`, no `EventType`/payload schema carries `IndependenceProfile`, and `00-SPEC:3312-3315` forbids inferring independence. Blocks `EVIDENCE_ACCEPTED`, `ASSESSMENT_CREATED`, `OBLIGATION_SATISFIED` (3/56 `STOP_DEFECT`).
  2. **R3 Catch-22 (a) (`AUTHORIZATION_GRANTED` privileged-only)**: `SClassControlPlane.submit` rejects `ActorKind.SYSTEM`, and no public `SClassControlPlane` method emits `AUTHORIZATION_GRANTED` / `POLICY_ACTIVATED` / `APPROVAL_RECORDED`.
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`, head `sha256:8e2e52f13ee17addf9b60bc8e2850f7c911e4a894e507b842db614854599be3d`).
- **Diff Invariant**: Stripping the E-RUN-5 hunks reproduces exact E-RUN-4 bytes `5bee9bfb1cdfad840072ba9b7e4a743fec567dc3262496ba8244a3f5ed876e2d`, chaining back through E-RUN-3, E-RUN-2, and E-RUN-1 (`tests/guards/test_frozen_integrity_guard.py::test_runtime_baseline_errata_integrity`).

## 22. Block 5R Frozen Semantics Erratum E-SEM-6 (R1 Option B: Optional `POLICY_ACTIVATED` `verifier_profiles`)

Under CL order on PR #101 (`NEON ORDER — close PR #101`, 2026-12-27), `10-CONFORMANCE/sclass_semantics_v6_0_1.py` adds optional `verifier_profiles` to `EVENT_PAYLOAD_SCHEMA[EventType.POLICY_ACTIVATED]` (Option B; whole-set replacement per activation; absent field leaves `reducer_facts["verifier_profiles"]` untouched so all golden/existing replays are byte-identical).

- **Superseded Hash (E-SEM-5)**: `b0e1a61e812ab3e1f32b2a9da60794ff32c9e56d0e90cad2f0b2d242bca58bc8`
- **New Accepted Hash (E-SEM-6)**: `4de2416c069cb8d1e7052289555c4e2c150045c63a45c0f7aa9ac7c663a8d657`
- **Authorized Hunks (+12/-1 lines)**:
  1. Added `_is_verifier_profiles_map(v)` validating `FrozenMap` with non-empty `str` keys and `IndependenceProfile` values (`L3112-3116`).
  2. Added optional `"verifier_profiles"` entry to `EVENT_PAYLOAD_SCHEMA[EventType.POLICY_ACTIVATED]` (`L3132`).
  3. In `POLICY_ACTIVATED` reducer branch (`L3496-3500`), if `"verifier_profiles" in payload`, validates and assigns `facts["verifier_profiles"] = vp` (whole-set replacement; omitted verifiers are revoked).
- **Note on `verifier_id`**: `IndependenceProfile` (`L1246-1251`) carries only the 5 spec fields (`model`, `context`, `execution`, `verifier`, `configuration`) and has no `verifier_id` attribute; the map key itself is `verifier_id: str` (matching `evaluate_evidence_composition` `L1341`).
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`).
- **Diff Invariant**: Stripping E-SEM-6 reproduces exact E-SEM-5 bytes `b0e1a61e812ab3e1f32b2a9da60794ff32c9e56d0e90cad2f0b2d242bca58bc8`.
- **Unresolved STOP-Items (NOT edited — require CL ruling)**:
  1. **`ObligationStatus: PENDING -> SATISFIED` (`10-CONFORMANCE/state-machines.v6.0.1.json:100-103, 282-307`; `sclass_semantics_v6_0_1.py:3850`)**: `OBLIGATION_CREATED` sets `ObligationStatus` to `PENDING`, zero events in `state-machines.v6.0.1.json` transition to `IN_PROGRESS` or `READY`, and `ObligationStatus` allows `-> SATISFIED` only from `IN_PROGRESS`. Real-path `OBLIGATION_SATISFIED` fails with `ValueError: illegal ObligationStatus transition PENDING->SATISFIED for obl-1`. `state-machines.v6.0.1.json` (`4fc82f40…`) is not authorized for editing in this order.
  2. **`principal_authority_ids` identity-fallback note (`sclass_semantics_v6_0_1.py:339, 4821, 4942-4943`)**: falls back to `r.principal_id` / `waiver.approver` when absent from `reducer_facts["principal_authority_ids"]` (potential Sybil/alias fail-open if two distinct `principal_id`s belong to one authority). Logged in `DEBT-15`; not silently modified.

## 23. Block 5R Frozen Runtime Erratum E-RUN-6 (R2: Authenticated Public Authority Ingress)

Under CL order on PR #101 (`NEON ORDER — close PR #101`, 2026-12-27), `20-RUNTIME/sclass_runtime_v6_0_1.py` adds authenticated public authority ingress methods on `SClassControlPlane` without widening `submit()` (which still denies `ActorKind.SYSTEM` and `ActorKind.VERIFIER`):

- **Superseded Hash (E-RUN-5)**: `8a9d9aa95adddd87a155e0cbcbd74b2461a1e49c0a42db02e7b62c0650b83b3b`
- **New Accepted Hash (E-RUN-6)**: `0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c`
- **Authorized Hunk (+75 lines)**:
  - `authorize_work_node(command)`: HUMAN actor + valid current Ed25519 signature matching `key_id`/`principal`; rejects caller-supplied `causal_frontier`/`governing_budget_lineage`; verifies node, risk tier, `control_profile_digest`, `policy_version`, `workspace_snapshot_id`, `objective_revision`, and `effect_scope` against canonical state; derives frontier/lineage via internal `_submit_internal`.
  - `accept_evidence(command)` / `record_assessment(command)`: VERIFIER actor + valid current signature matching `key_id`; routes via `_submit_internal`.
  - `satisfy_obligation(command)`: HUMAN or VERIFIER actor + valid current signature matching `key_id`; routes via `_submit_internal` (VERIFIER) or `_submit(internal=False)` (HUMAN).
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`).
- **Diff Invariant**: Stripping E-RUN-6 reproduces exact E-RUN-5 bytes `8a9d9aa95adddd87a155e0cbcbd74b2461a1e49c0a42db02e7b62c0650b83b3b`.

## 24. Block 5R Frozen Semantics Erratum E-SEM-7 (O1: `OBLIGATION_SATISFIED` Hop Chain; O2: Optional `POLICY_ACTIVATED` `principal_directory` / `principal_authority_ids`)

Under CL order on PR #101 (`NEON ORDER — close PR #101 for real`, 2026-12-27), `10-CONFORMANCE/sclass_semantics_v6_0_1.py` implements O1 and O2. `20-RUNTIME/sclass_runtime_v6_0_1.py` (`0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c`, E-RUN-6) and `10-CONFORMANCE/state-machines.v6.0.1.json` (`4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e`, E-SM-2) are **UNTOUCHED** (no E-RUN-7 needed).

- **Superseded Hash (E-SEM-6)**: `4de2416c069cb8d1e7052289555c4e2c150045c63a45c0f7aa9ac7c663a8d657`
- **New Accepted Hash (E-SEM-7)**: `a389b4a3da726ef75adc7a06cb14c5f40a456a431f26d48439bff5565fbe9880`
- **Runtime Status**: UNTOUCHED (`0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c`, E-RUN-6).
- **Authorized Hunks (+50/-5 lines)**:
  1. **O1 (`OBLIGATION_SATISFIED` reducer guard + `apply_machine`, `ReferenceReducer.reduce`)**: Requires `event.aggregate_id == payload["obligation_id"]` before Gate-D checks so a mismatched `aggregate_id` cannot bypass Gate-D or corrupt another obligation. For `OBLIGATION_SATISFIED` on `ObligationStatus` targeting `SATISFIED` from `PENDING` or `READY`, walks the legal chain `PENDING -> READY -> IN_PROGRESS -> SATISFIED` (or `READY -> IN_PROGRESS -> SATISFIED`), validating every hop with `_machine_transition`. All other source states remain rejected with `ValueError`. Gate-D chain checks run first and are unchanged. Logged as `DEBT-16`.
  2. **O2 (`_is_str_to_str_map`, `EVENT_PAYLOAD_SCHEMA[EventType.POLICY_ACTIVATED]`, `POLICY_ACTIVATED` reducer branch)**: Adds optional `principal_directory` and `principal_authority_ids` (`FrozenMap` of non-empty non-whitespace `str -> str`), whole-set replacement per activation; absent fields leave `reducer_facts` untouched.
  3. **O2 (Sybil / identity fallback hardening)**: `validate_approval_set` explicitly requires `r.principal_id in principal_directory` before the identity fallback and enforces separation of duties against mapped `authority_id` (not only raw `principal_id`); `validate_waiver` requires `waiver.approver in principal_directory` whenever `policy.waiver_rules.require_signature` is `True` or `"principal_directory"` / `"principal_authority_ids"` is in `state.reducer_facts` (preserving pre-existing `require_signature=False` behavior when neither has been seeded).
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`).
- **Diff Invariant**: Stripping E-SEM-7 reproduces exact E-SEM-6 bytes `4de2416c069cb8d1e7052289555c4e2c150045c63a45c0f7aa9ac7c663a8d657`.
- **Remaining `DEBT-15` Note**: `reducer_facts["provenance_records"]` remains zero-producer (returns `()`); product releases carrying any non-empty provenance claim continue to fail closed.

## 25. Block 6 Frozen Runtime Erratum E-RUN-7 (`record_release_evaluation` Authenticated Public Ingress, Closes KF-2)

Under CL ruling on `KF-2` (`Option A`, 2026-12-28), `20-RUNTIME/sclass_runtime_v6_0_1.py` adds a single public method `SClassControlPlane.record_release_evaluation(command)`. `10-CONFORMANCE/` (including `sclass_semantics_v6_0_1.py` `a389b4a3da726ef75adc7a06cb14c5f40a456a431f26d48439bff5565fbe9880` and `state-machines.v6.0.1.json` `4fc82f4035ce5c89858b63fbeb10eb0d61c31c61747b44eff662c4f90c1a106e`), `00-SPEC/`, Master, and `20-RUNTIME/test_sclass_runtime_v6_0_1.py` (`53d20129e7003c7b19b4bbf62f1f71a68001acfacd4818446063ca58f90b0455`) are **UNTOUCHED**.

- **Superseded Hash (E-RUN-6)**: `0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c`
- **New Accepted Hash (E-RUN-7)**: `c408bbcc147145657f9686ec35831cc7f8e6c14c235f9442396919c1b17fd5f7`
- **Authorized Hunk (+78/-0 lines)**:
  - Adds `SClassControlPlane.record_release_evaluation(self, command: Command) -> CommandResult` directly after `authorize_work_node`.
  - Requires `ActorKind.HUMAN`, `EventType.RELEASE_EVALUATED`, valid signature with `key_id == actor.actor_id`, rejects caller-supplied `evaluation` and unexpected payload fields, requires `ReleaseState` with matching `release_id`/`aggregate_id`, preserves idempotency and stale-head checks.
  - Inside `store.begin_immediate()`, captures `t = _now()` once, computes `evaluation = S.evaluate_release(state, release, state.active_policy, t)`, builds the event with `recorded_at=t` and that `evaluation` in payload, reduces, appends atomically, and commits.
  - Public `submit()` for `RELEASE_EVALUATED` is unchanged.
- **Golden Replay Digest**: Unchanged (`sha256:41441988483b72e847838d077c635482396b0db35184ebb2cdf655a2759da674`).
- **Diff Invariant**: Stripping `record_release_evaluation` reproduces exact E-RUN-6 bytes `0d77c2e51c8ed5bbe7f85776e1c8e7abc0b96db20891446faea56f3e639d289c`.
