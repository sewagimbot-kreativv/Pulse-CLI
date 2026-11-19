// ==========================================================================
// FIOS Arch Layout · POSITION SIZING (modul murni)
// Satu-satunya tempat matematika sizing dihitung di UI (Calculate Once,
// Consume Everywhere). Konsumen: decision.js.
//
// Aturan:
//   - Hanya berlaku untuk SAHAM (lot 100 lembar). Indeks → null (jujur:
//     FIOS tidak menebak multiplier kontrak derivatif).
//   - Aritmetika bilangan bulat Rupiah: harga IDX adalah integer, sehingga
//     tidak ada galat floating-point pada harga/lot.
//   - Tanpa fee/slippage: angka ini estimasi alokasi, bukan proyeksi PnL.
// ==========================================================================
(function () {
    'use strict';

    var LOT_SIZE = 100;

    function valid(v) { return typeof v === 'number' && isFinite(v) && v > 0; }

    function compute(input) {
        var entry = input && Number(input.entry);
        var sl = input && Number(input.sl);
        var tp1 = input && Number(input.tp1);
        var tp2 = input && Number(input.tp2);
        var maxRisk = input && Number(input.maxRisk);
        var isIndex = !!(input && input.isIndex);

        if (isIndex) return null;
        if (!valid(entry) || !valid(sl) || !valid(maxRisk)) return null;
        if (sl >= entry) return null; // stop loss harus di bawah entry untuk posisi long

        var riskPerShare = Math.round(entry) - Math.round(sl);
        if (riskPerShare < 1) return null;

        var lots = Math.floor(Math.floor(maxRisk / riskPerShare) / LOT_SIZE);
        if (lots < 1) lots = 0; // kekurangan modal bukan alasan menampilkan lot palsu

        var shares = lots * LOT_SIZE;
        var capital = shares * Math.round(entry);
        var riskActual = shares * riskPerShare;

        return {
            lots: lots,
            shares: shares,
            capital: capital,
            riskPerShare: riskPerShare,
            riskActual: riskActual,
            maxRisk: maxRisk,
            gainTp1: valid(tp1) ? shares * Math.max(0, Math.round(tp1) - Math.round(entry)) : null,
            gainTp2: valid(tp2) ? shares * Math.max(0, Math.round(tp2) - Math.round(entry)) : null
        };
    }

    function compactRp(v) {
        if (v === null || v === undefined || !isFinite(v)) return '—';
        var abs = Math.abs(v);
        if (abs >= 1e12) return 'Rp ' + (v / 1e12).toFixed(2) + 'T';
        if (abs >= 1e9) return 'Rp ' + (v / 1e9).toFixed(2) + 'B';
        if (abs >= 1e6) return 'Rp ' + (v / 1e6).toFixed(2) + 'M';
        return 'Rp ' + Math.round(v).toLocaleString('id-ID');
    }

    window.PulseArchSizing = {
        LOT_SIZE: LOT_SIZE,
        compute: compute,
        compactRp: compactRp
    };
})();
