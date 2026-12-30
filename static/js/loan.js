/* AURIS Bank — loan EMI previews */
(function () {
  'use strict';

  const csrf = null; // GET only; no token needed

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
    const result = document.getElementById('emiResult');
    const total = document.getElementById('emiTotal');
    const hint = document.getElementById('emiHint');

    const productData = JSON.parse(document.getElementById('productData')?.textContent || '{}');

    function syncProduct() {
      const product = productData[productSelect.value];
      if (!product) return;
      amountInput.min = product.min_amount;
      amountInput.max = product.max_amount;
      tenureInput.min = product.min_tenure;
      tenureInput.max = product.max_tenure;
      if (!amountInput.value) amountInput.value = product.min_amount;
      if (!tenureInput.value) tenureInput.value = product.min_tenure;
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
      if (result) result.textContent = formatCurrency(monthly);
      if (total) total.textContent = `Total payable ${formatCurrency(monthly * months)} over ${months} months`;
    }

    productSelect.addEventListener('change', () => { syncProduct(); update(); });
    amountInput.addEventListener('input', update);
    tenureInput.addEventListener('input', update);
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
