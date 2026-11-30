import numpy as np

def asignar_fotometria_a_tracks(tracks_deepsort, candidatos_sep, r_match=15.0):
    """
    Une cada track de DeepSORT con su medición fotométrica de SEP.

    Parámetros
    ----------
    tracks_deepsort : list
        Lista de objetos `Track` confirmados por DeepSORT. Cada track debe disponer de ``track.to_ltrb()`` → (x1, y1, x2, y2).
    candidatos_sep : list
        Lista de objetos ``StarCandidate`` con atributos ``x``, ``y``, ``flux``, ``snr`` y ``fwhm``.
    r_match : float, opcional
        Radio (en píxeles) dentro del cual buscar el candidato SEP más cercano al centro del bbox del track. Debe ser menor que la separación típica entre estrellas.

    Retorna
    -------
    dict
        ``track_id → StarCandidate`` (``None`` si no hubo match fotométrico).
    """
    resultado = {}

    for track in tracks_deepsort:
        if not track.is_confirmed():
            continue

        tid = track.track_id
        ltrb = track.to_ltrb()                # (x1, y1, x2, y2)
        cx = (ltrb[0] + ltrb[2]) / 2.0
        cy = (ltrb[1] + ltrb[3]) / 2.0

        mejor = None
        dist_min = r_match
        for cand in candidatos_sep:
            d = np.hypot(cand.x - cx, cand.y - cy)
            if d < dist_min:
                dist_min = d
                mejor = cand
        if mejor is not None:
            mejor.id = tid
            resultado[tid] = mejor
        else:
            resultado[tid] = None
    return resultado
