"""Compare fixed and switched background references; diagnostic only.

Both conditions use direct ORB matching against the active reference. A local
anchor-to-current homography is inverted to map current pixels to the anchor.
Mapping to frame 1 is anchor_to_frame1 @ inverse(anchor_to_current). An
independent anchor never acquires a frame-1 transform by implication.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from compare_camera_matching import ORB_SETTINGS, RATIO, orb_correspondences
from diagnose_camera_motion import PRIVATE_ROOT, THRESHOLDS, background_mask, compose_to_reference, estimate_link
from video_timestamps import read_frame_timestamps


def assess_transforms(anchor_to_current, anchor_to_first, width, height, frame_number):
    """Return separate local acceptance, algebraic connection and global quality."""
    result = {'local_valid': False, 'local_reason': None, 'current_to_anchor': None,
              'first_composition_possible': False, 'first_quality_valid': False,
              'first_reason': None, 'first_overlap': None, 'current_to_first': None}
    if anchor_to_current is None:
        result['local_reason'] = 'local_estimate_rejected'
        result['first_reason'] = 'local_estimate_rejected'
        return result
    local, _, reason = compose_to_reference(np.eye(3), anchor_to_current, width, height, 0)
    result['local_reason'] = reason
    if local is None:
        result['first_reason'] = 'local_transform_invalid'
        return result
    result['local_valid'] = True
    result['current_to_anchor'] = local.tolist()
    if anchor_to_first is None:
        result['first_reason'] = 'anchor_not_connected'
        return result
    try:
        candidate = np.asarray(anchor_to_first, dtype=float) @ local
        if not np.isfinite(candidate).all() or abs(candidate[2, 2]) < 1e-10:
            raise ValueError()
        candidate /= candidate[2, 2]
        if not np.isfinite(np.linalg.cond(candidate)):
            raise ValueError()
    except (ValueError, np.linalg.LinAlgError):
        result['first_reason'] = 'invalid_composition'
        return result
    result['first_composition_possible'] = True
    matrix, overlap, reason = compose_to_reference(np.asarray(anchor_to_first), anchor_to_current, width, height, frame_number - 1)
    result['first_overlap'] = overlap
    result['first_reason'] = reason
    result['first_quality_valid'] = matrix is not None
    result['current_to_first'] = matrix.tolist() if matrix is not None else None
    return result


def frame_boxes(row):
    return row['manual_exclusion_boxes'] + ([row['automatic_runner_box']] if row['automatic_runner_box'] else [])


def run(video, diagnostics, output, ffprobe, start=216, end=240, switch=225, switch_reason='operator-selected'):
    if not (1 <= start <= switch <= end <= 240):
        raise ValueError('Require 1 <= start <= switch <= end <= 240')
    out = output.expanduser().resolve()
    try: out.relative_to(PRIVATE_ROOT)
    except ValueError as e: raise ValueError('Output must be under storage/app/private') from e
    if out == PRIVATE_ROOT or out.exists(): raise ValueError('Output directory must be new')
    saved = json.loads(diagnostics.read_text())
    if saved['thresholds'] != THRESHOLDS: raise ValueError('Saved thresholds differ')
    rows = saved['frames']
    if len(rows) < end: raise ValueError('Saved diagnostic is missing frames')
    timestamps = read_frame_timestamps(str(video), ffprobe)
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened(): raise ValueError('Cannot open input video')
    frames = {}
    try:
        for n in range(1, end + 1):
            ok, frame = capture.read()
            if not ok: raise ValueError('Video ended before requested frame')
            if n == 1 or start <= n <= end:
                frames[n] = frame
    finally:
        capture.release()
    height, width = frames[1].shape[:2]
    if any(frames[n].shape != frames[1].shape for n in frames): raise ValueError('Frame dimensions changed')
    if any(abs(rows[n-1]['timestamp_seconds'] - (timestamps[n-1]-timestamps[0])) > 1e-6 for n in frames):
        raise ValueError('Video timeline does not match saved diagnostic')
    anchor_record = rows[switch-1]
    anchor_to_first = np.asarray(anchor_record['current_to_reference']) if anchor_record['reference_valid'] and anchor_record['current_to_reference'] is not None else None
    masks = {}
    for n in frames:
        boxes = frame_boxes(rows[n-1])
        if not boxes: raise ValueError('Saved runner exclusion unavailable')
        masks[n] = background_mask(width, height, boxes)
    out.mkdir(mode=0o700, parents=True)
    grayscale = {n: cv2.cvtColor(f, cv2.COLOR_BGR2GRAY) for n,f in frames.items()}
    results=[]
    selected={switch-1,switch,switch+1,230,233,234,235,end}
    for n in range(start,end+1):
        conditions={}
        for label in ('fixed', 'switched'):
            ref = switch if label == 'switched' and n >= switch else 1
            ref_to_first = anchor_to_first if ref == switch else np.eye(3)
            if ref == n:
                link = np.eye(3)
                metrics = {'valid': True, 'reason': 'reference_frame', 'correspondences': None,
                           'inliers': None, 'training_count': None, 'holdout_count': None,
                           'inlier_ratio': None, 'holdout_median_error_px': None,
                           'inlier_spread_fraction': None}
                counts = None
            else:
                old,new,counts=orb_correspondences(grayscale[ref],grayscale[n],masks[ref],masks[n])
                link,metrics,_,_=estimate_link(old,new,width,height)
            state=assess_transforms(link,ref_to_first,width,height,n)
            if link is None:
                state['local_reason']=metrics['reason']
            conditions[label]={'reference_frame':ref,'method':'ORB direct', 'matching_counts':counts,
                               'estimate':metrics,**state}
        results.append({'frame_number':n,'timestamp_seconds':float(timestamps[n-1]-timestamps[0]), 'conditions':conditions})
        if n in selected:
            panels=[]
            for label in ('fixed','switched'):
                c=conditions[label]; base=frames[c['reference_frame']]
                if c['local_valid']:
                    aligned=cv2.warpPerspective(frames[n],np.asarray(c['current_to_anchor']),(width,height))
                    panel=cv2.addWeighted(base,.5,aligned,.5,0)
                else:
                    panel=base.copy()
                text=f'{label} frame {n} / ref {c["reference_frame"]} local={c["local_reason"]} global={c["first_reason"]}'
                cv2.rectangle(panel,(0,0),(width,30),(0,0,0),-1)
                cv2.putText(panel,text,(8,21),cv2.FONT_HERSHEY_SIMPLEX,.48,(255,255,255),1,cv2.LINE_AA)
                panels.append(panel)
            if not cv2.imwrite(str(out/f'comparison-{n:03d}.jpg'),np.hstack(panels)): raise OSError('Could not write image')
    # Compare each side of the switch in the common frame-1 coordinate system.
    # The pre-switch estimate is direct ORB; the anchor transform is the saved
    # sequential chain, so any discontinuity cannot be attributed uniquely.
    if switch - 1 >= start:
        before = results[switch - 1 - start]['conditions']['fixed']
        if before['first_quality_valid'] and anchor_to_first is not None:
            panels = []
            for n, transform, label in [
                (switch - 1, before['current_to_first'], 'before: direct ORB to frame 1'),
                (switch, anchor_to_first, 'switch: saved chain to frame 1'),
            ]:
                aligned = cv2.warpPerspective(frames[n], np.asarray(transform), (width, height))
                panel = cv2.addWeighted(frames[1], .5, aligned, .5, 0)
                cv2.rectangle(panel, (0, 0), (width, 30), (0, 0, 0), -1)
                cv2.putText(panel, f'frame {n}: {label}', (8, 21), cv2.FONT_HERSHEY_SIMPLEX, .5, (255,255,255), 1)
                panels.append(panel)
            if not cv2.imwrite(str(out/'switch-boundary-frame1.jpg'), np.hstack(panels)):
                raise OSError('Could not write switch-boundary image')
    report={'video_identity_warning':'Caller must supply exactly the same video as the saved diagnostic; timestamps alone do not verify identity.',
            'range':[start,end], 'switch_frame':switch,
            'switch_reason':switch_reason,
            'switch_anchor_saved_overlap':anchor_record['reference_overlap'],
            'switch_anchor_reference_valid':bool(anchor_record['reference_valid']),
            'reference_frame1_anchor_source':'saved diagnostic; accumulated drift is not independently verified',
            'thresholds':THRESHOLDS,'orb_settings':ORB_SETTINGS,'orb_ratio':RATIO,
            'ranged_exclusions':saved['ranged_exclusions'], 'common_ground_truth':'unavailable', 'frames':results}
    (out/'comparison.json').write_text(json.dumps(report,indent=2,allow_nan=False),encoding='utf-8')
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('video',type=Path);parser.add_argument('diagnostics',type=Path);parser.add_argument('output',type=Path)
    parser.add_argument('--ffprobe',default='ffprobe');parser.add_argument('--start',type=int,default=216)
    parser.add_argument('--end',type=int,default=240);parser.add_argument('--switch',type=int,default=225)
    parser.add_argument('--switch-reason',default='operator-selected',help='Reason for the diagnostic switch frame')
    args=parser.parse_args()
    try: report=run(args.video,args.diagnostics,args.output,args.ffprobe,args.start,args.end,args.switch,args.switch_reason)
    except (ValueError,OSError,RuntimeError,IndexError,cv2.error) as e: parser.exit(1,f'Diagnostic failed: {e}\n')
    print(f"Processed {len(report['frames'])} frames; private output only.")

if __name__ == '__main__': main()
