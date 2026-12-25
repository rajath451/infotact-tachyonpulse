//! PyO3 native module bindings accepting batched folded-stack arrays directly from Python.

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::{PyDict, PyList};

use crate::diff_engine::{check_blocker, diff_folded_trees};
use crate::parser::{
    aggregate_folded_batch, aggregate_folded_lines, parse_folded_batch, parse_folded_lines,
    utc_now_iso, FoldedRecord, StackAggregate, StackCounter,
};

const VALID_MODES: [&str; 4] = ["wall", "cpu", "gil", "exception"];

fn validate_mode(mode: &str) -> PyResult<()> {
    if VALID_MODES.contains(&mode) {
        Ok(())
    } else {
        Err(PyValueError::new_err(format!(
            "Unsupported profiling mode {mode:?}; expected one of {VALID_MODES:?}"
        )))
    }
}

fn validate_pid(pid: u64) -> PyResult<()> {
    if pid >= 1 {
        Ok(())
    } else {
        Err(PyValueError::new_err("pid must be >= 1"))
    }
}

fn records_to_py<'py>(py: Python<'py>, parsed: Vec<FoldedRecord>) -> PyResult<Bound<'py, PyList>> {
    let out = PyList::empty(py);
    for rec in parsed {
        let row = PyDict::new(py);
        row.set_item("frames", rec.frames)?;
        row.set_item("sample_count", rec.sample_count)?;
        if let Some(tid) = rec.thread_id {
            row.set_item("thread_id", tid)?;
        }
        out.append(row)?;
    }
    Ok(out)
}

fn aggregates_to_py<'py>(
    py: Python<'py>,
    items: &[StackAggregate],
    pid: u64,
    mode: &str,
) -> PyResult<Bound<'py, PyList>> {
    let out = PyList::empty(py);
    let ts = utc_now_iso();
    for item in items {
        let row = PyDict::new(py);
        row.set_item("type", "stack_aggregate")?;
        row.set_item("timestamp", &ts)?;
        row.set_item("pid", pid)?;
        row.set_item("mode", mode)?;
        row.set_item("stack", &item.stack)?;
        row.set_item("sample_count", item.sample_count)?;
        row.set_item("percentage", item.percentage)?;
        out.append(row)?;
    }
    Ok(out)
}

/// Parse semicolon-delimited folded stack text (`[tid:<id>;]a;b;c <count>`) into Python dicts.
#[pyfunction]
#[pyo3(name = "parse_folded_lines")]
pub fn parse_folded_lines_py<'py>(py: Python<'py>, lines: &str) -> PyResult<Bound<'py, PyList>> {
    let parsed = py
        .detach(|| parse_folded_lines(lines))
        .map_err(|e| PyValueError::new_err(e.message))?;
    records_to_py(py, parsed)
}

/// Parse a Python list of folded-stack strings directly in Rust (GIL-released).
#[pyfunction]
#[pyo3(name = "parse_folded_batch")]
pub fn parse_folded_batch_py<'py>(
    py: Python<'py>,
    batches: Vec<String>,
) -> PyResult<Bound<'py, PyList>> {
    let parsed = py
        .detach(|| parse_folded_batch(&batches))
        .map_err(|e| PyValueError::new_err(e.message))?;
    records_to_py(py, parsed)
}

/// Parse and aggregate folded-stack lines in Rust HashMap and return sorted `stack_aggregate` dicts.
#[pyfunction]
#[pyo3(name = "aggregate_folded_lines", signature = (lines, pid=1, mode="wall"))]
pub fn aggregate_folded_lines_py<'py>(
    py: Python<'py>,
    lines: &str,
    pid: u64,
    mode: &str,
) -> PyResult<Bound<'py, PyList>> {
    validate_pid(pid)?;
    validate_mode(mode)?;
    let aggs = py
        .detach(|| aggregate_folded_lines(lines))
        .map_err(|e| PyValueError::new_err(e.message))?;
    aggregates_to_py(py, &aggs, pid, mode)
}

/// Aggregate a Python list of folded-stack strings directly in Rust without Python GIL stalls.
#[pyfunction]
#[pyo3(name = "aggregate_folded_batch", signature = (batches, pid=1, mode="wall"))]
pub fn aggregate_folded_batch_py<'py>(
    py: Python<'py>,
    batches: Vec<String>,
    pid: u64,
    mode: &str,
) -> PyResult<Bound<'py, PyList>> {
    validate_pid(pid)?;
    validate_mode(mode)?;
    let aggs = py
        .detach(|| aggregate_folded_batch(&batches))
        .map_err(|e| PyValueError::new_err(e.message))?;
    aggregates_to_py(py, &aggs, pid, mode)
}

/// Compare normalized Commit A (baseline) vs Commit B (target) folded arrays in Rust (`FR-05`).
#[pyfunction]
#[pyo3(name = "diff_folded_trees", signature = (baseline_batches, target_batches, min_abs_delta_pct=0.0))]
pub fn diff_folded_trees_py<'py>(
    py: Python<'py>,
    baseline_batches: Vec<String>,
    target_batches: Vec<String>,
    min_abs_delta_pct: f64,
) -> PyResult<Bound<'py, PyDict>> {
    let summary = py
        .detach(|| diff_folded_trees(&baseline_batches, &target_batches, min_abs_delta_pct))
        .map_err(|e| PyValueError::new_err(e.message))?;

    let diff_list = PyList::empty(py);
    for diff in summary.diffs {
        let item = PyDict::new(py);
        item.set_item("stack", diff.stack)?;
        item.set_item("baseline_pct", diff.baseline_pct)?;
        item.set_item("target_pct", diff.target_pct)?;
        item.set_item("delta_pct", diff.delta_pct)?;
        item.set_item("status", diff.status)?;
        diff_list.append(item)?;
    }

    let out = PyDict::new(py);
    out.set_item("diffs", diff_list)?;
    out.set_item("baseline_total_samples", summary.baseline_total_samples)?;
    out.set_item("target_total_samples", summary.target_total_samples)?;
    out.set_item("regression_count", summary.regression_count)?;
    out.set_item("improvement_count", summary.improvement_count)?;
    out.set_item("unchanged_count", summary.unchanged_count)?;
    out.set_item("max_regression_pct", summary.max_regression_pct)?;
    out.set_item("max_improvement_pct", summary.max_improvement_pct)?;
    Ok(out)
}

fn strip_line_suffix(label: &str) -> &str {
    let clean = label.trim();
    if let Some((prefix, suffix)) = clean.rsplit_once(':') {
        if !prefix.is_empty() && !suffix.is_empty() && suffix.chars().all(|c| c.is_ascii_digit()) {
            return prefix;
        }
    }
    clean
}

/// Evaluate whether a synchronous coroutine execution duration exceeded `threshold_ms`.
#[pyfunction]
#[allow(clippy::too_many_arguments)]
#[pyo3(
    name = "evaluate_blocker",
    signature = (coroutine, duration_ms, threshold_ms=20.0, critical_ms=50.0, pid=1, stack=None, culprit=None)
)]
pub fn evaluate_blocker_py<'py>(
    py: Python<'py>,
    coroutine: &str,
    duration_ms: f64,
    threshold_ms: f64,
    critical_ms: f64,
    pid: u64,
    stack: Option<&str>,
    culprit: Option<&str>,
) -> PyResult<Option<Bound<'py, PyDict>>> {
    validate_pid(pid)?;
    let res = check_blocker(coroutine, duration_ms, threshold_ms, critical_ms)
        .map_err(|e| PyValueError::new_err(e.message))?;
    match res {
        None => Ok(None),
        Some(alert) => {
            let resolved_culprit = culprit
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .map(strip_line_suffix)
                .unwrap_or_else(|| strip_line_suffix(alert.coroutine.as_str()));
            let resolved_stack = stack
                .map(str::trim)
                .filter(|s| !s.is_empty())
                .unwrap_or(resolved_culprit);

            let dict = PyDict::new(py);
            dict.set_item("type", "blocker_alert")?;
            dict.set_item("timestamp", utc_now_iso())?;
            dict.set_item("pid", pid)?;
            dict.set_item("coroutine", &alert.coroutine)?;
            dict.set_item("culprit", resolved_culprit)?;
            dict.set_item("stack", resolved_stack)?;
            dict.set_item("duration_ms", alert.duration_ms)?;
            dict.set_item("threshold_ms", alert.threshold_ms)?;
            dict.set_item("severity", alert.severity)?;
            dict.set_item("message", alert.message)?;
            Ok(Some(dict))
        }
    }
}

/// Stateful high-speed Rust HashMap stack counter exposed to Python via PyO3.
#[pyclass(name = "StackCounter")]
pub struct PyStackCounter {
    inner: StackCounter,
    pid: u64,
    mode: String,
}

#[pymethods]
impl PyStackCounter {
    #[new]
    #[pyo3(signature = (pid=1, mode="wall"))]
    fn new(pid: u64, mode: &str) -> PyResult<Self> {
        validate_pid(pid)?;
        validate_mode(mode)?;
        Ok(Self {
            inner: StackCounter::new(),
            pid,
            mode: mode.to_owned(),
        })
    }

    fn add_folded_lines(&mut self, py: Python<'_>, lines: &str) -> PyResult<usize> {
        let inner = &mut self.inner;
        py.detach(|| inner.add_folded_lines(lines))
            .map_err(|e| PyValueError::new_err(e.message))
    }

    fn add_folded_batch(&mut self, py: Python<'_>, batches: Vec<String>) -> PyResult<usize> {
        let inner = &mut self.inner;
        py.detach(|| inner.add_folded_batch(&batches))
            .map_err(|e| PyValueError::new_err(e.message))
    }

    #[pyo3(signature = (frames, sample_count=1))]
    fn add_frames(&mut self, frames: Vec<String>, sample_count: u64) -> PyResult<()> {
        self.inner
            .add_frames(&frames, sample_count)
            .map_err(|e| PyValueError::new_err(e.message))
    }

    fn total_samples(&self) -> u64 {
        self.inner.total_samples()
    }

    fn unique_stacks(&self) -> usize {
        self.inner.unique_stacks()
    }

    fn clear(&mut self) {
        self.inner.clear();
    }

    fn summarize<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
        let items = self.inner.summarize();
        aggregates_to_py(py, &items, self.pid, &self.mode)
    }
}

/// Register all Python functions and classes on the native extension module.
pub fn register_module(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add_function(wrap_pyfunction!(parse_folded_lines_py, m)?)?;
    m.add_function(wrap_pyfunction!(parse_folded_batch_py, m)?)?;
    m.add_function(wrap_pyfunction!(aggregate_folded_lines_py, m)?)?;
    m.add_function(wrap_pyfunction!(aggregate_folded_batch_py, m)?)?;
    m.add_function(wrap_pyfunction!(diff_folded_trees_py, m)?)?;
    m.add_function(wrap_pyfunction!(evaluate_blocker_py, m)?)?;
    m.add_class::<PyStackCounter>()?;
    Ok(())
}
