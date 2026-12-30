/* AURIS Bank — loan EMI previews with interactive range sliders */
(function () {
  'use strict';

  function emi(principal, annualRate, months) {
    const rate = parseFloat(annualRate) / 1200;
    if (!principal || !months || months <= 0) return 0;
    if (!rate) return principal / months;
    const factor = Math.pow(1 + rate, months);
    return (principal * rate * factor) / (factor - 1);
  }

  function formatCurrency(value) {
    return '₹' + Number(value).toLocaleString('en-IN', {
      minimumFractionDigits: 2, maximumFractionDigits: 2,
    });
  }

  // Portal calculator
  const form = document.getElementById('emiForm');
  if (form) {
    const productSelect = document.getElementById('emiProduct');
    const amountInput = document.getElementById('emiAmount');
    const tenureInput = document.getElementById('emiTenure');
    const amountSlider = document.getElementById('emiAmountSlider');
    const tenureSlider = document.getElementById('emiTenureSlider');
    const result = document.getElementById('emiResult');
    const total = document.getElementById('emiTotal');
    const breakdown = document.getElementById('emiBreakdown');
    const principalBar = document.getElementById('emiPrincipalBar');
    const interestBar = document.getElementById('emiInterestBar');
    const hint = document.getElementById('emiHint');

    const productData = JSON.parse(document.getElementById('productData')?.textContent || '{}');

    function syncProduct() {
      const product = productData[productSelect.value];
      if (!product) return;
      amountInput.min = product.min_amount;
      amountInput.max = product.max_amount;
      tenureInput.min = product.min_tenure;
      tenureInput.max = product.max_tenure;

      const curAmt = parseFloat(amountInput.value);
      const curTen = parseInt(tenureInput.value, 10);
      if (!curAmt || curAmt < product.min_amount || curAmt > product.max_amount) {
        amountInput.value = product.min_amount;
      }
      if (!curTen || curTen < product.min_tenure || curTen > product.max_tenure) {
        tenureInput.value = product.min_tenure;
      }

      if (amountSlider) {
        amountSlider.min = product.min_amount;
        amountSlider.max = product.max_amount;
        amountSlider.step = product.max_amount - product.min_amount > 500000 ? 10000 : 1000;
        amountSlider.value = amountInput.value;
      }
      if (tenureSlider) {
        tenureSlider.min = product.min_tenure;
        tenureSlider.max = product.max_tenure;
        tenureSlider.value = tenureInput.value;
      }

      if (hint) {
        hint.textContent = `${product.name}: ${formatCurrency(product.min_amount)} – ${formatCurrency(product.max_amount)}, ${product.min_tenure}–${product.max_tenure} months at ${product.rate}% p.a.`;
      }
    }

    function update() {
      const product = productData[productSelect.value];
      if (!product) return;
      const amount = parseFloat(amountInput.value) || 0;
      const months = parseInt(tenureInput.value, 10) || 0;
      const monthly = emi(amount, product.rate, months);
      const totalPayable = monthly * months;
      const totalInterest = Math.max(0, totalPayable - amount);

      if (result) result.textContent = formatCurrency(monthly);
      if (total) total.textContent = `Total payable ${formatCurrency(totalPayable)}`;
      if (breakdown) breakdown.textContent = `Interest: ${formatCurrency(totalInterest)} over ${months} months`;

      if (principalBar && interestBar && totalPayable > 0) {
        const pPct = Math.max(1, Math.min(99, Math.round((amount / totalPayable) * 100)));
        principalBar.style.width = `${pPct}%`;
        interestBar.style.width = `${100 - pPct}%`;
      }
    }

    productSelect.addEventListener('change', () => { syncProduct(); update(); });
    amountInput.addEventListener('input', () => {
      if (amountSlider) amountSlider.value = amountInput.value;
      update();
    });
    tenureInput.addEventListener('input', () => {
      if (tenureSlider) tenureSlider.value = tenureInput.value;
      update();
    });
    if (amountSlider) {
      amountSlider.addEventListener('input', () => {
        amountInput.value = amountSlider.value;
        update();
      });
    }
    if (tenureSlider) {
      tenureSlider.addEventListener('input', () => {
        tenureInput.value = tenureSlider.value;
        update();
      });
    }
    syncProduct();
    update();
  }

  // Application form live estimate
  const applyAmount = document.getElementById('id_requested_amount') ||
    document.getElementById('loanAmount');
  const applyTenure = document.getElementById('id_tenure_months') ||
    document.getElementById('loanTenure');
  const applyResult = document.getElementById('applyEmi');
  const rateNode = document.getElementById('applyRate');

  if (applyAmount && applyTenure && applyResult && rateNode) {
    const rate = parseFloat(rateNode.dataset.rate) || 0;
    const update = () => {
      const amount = parseFloat(applyAmount.value) || 0;
      const months = parseInt(applyTenure.value, 10) || 0;
      const monthly = emi(amount, rate, months);
      applyResult.textContent = formatCurrency(monthly);
    };
    applyAmount.addEventListener('input', update);
    applyTenure.addEventListener('input', update);
    update();
  }
})();
